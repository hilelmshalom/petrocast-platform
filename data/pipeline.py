"""One isolated dbt build per run. Only validated exports advance latest.json."""
import argparse
import json
import os
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from data.source import COLUMNS, digest, download, prepare

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "data/dbt"
SPEC = json.loads((ROOT / "contracts/well_month_v1.json").read_text())
REGION = "us-central1"


def transform(day, run, target):
    variables = json.dumps({"day": str(day), "run_key": run})
    subprocess.run(["dbt", "build", "--project-dir", str(DBT), "--profiles-dir", str(DBT),
                    "--target", target, "--vars", variables], check=True)
    results = json.loads((DBT / "target/run_results.json").read_text())["results"]
    if not any(r["unique_id"].startswith("test.petrocast.blocking") for r in results) or any(r["status"] not in {"pass", "success"} for r in results):
        raise ValueError("Incomplete dbt build")
    return sum(r["adapter_response"].get("bytes_billed") or 0 for r in results)


def publish(pointer, generation, manifest):
    # If another run won the race, leave its pointer intact.
    pointer.upload_from_string(json.dumps(manifest), content_type="application/json",
                               if_generation_match=generation)


def run_pipeline(work, source_dir, project=None):
    start = time.monotonic()
    day = datetime.now(timezone.utc).date()
    run = day.strftime("%Y%m%d") + "_" + uuid.uuid4().hex[:12]
    work.mkdir(exist_ok=True, parents=True)
    manifest = {"schema_version": SPEC["version"], "run": run, "sources": {},
                "extracted_on": str(day), "revision": os.getenv("REVISION", "local")}
    if project:
        from google.cloud import storage, bigquery as bq
        os.environ["PROJECT_ID"] = project
        client = bq.Client(project=project, location=REGION)
        gcs = storage.Client(project=project)
        bronze = gcs.bucket(project + "-bronze")
        output = gcs.bucket(project + "-features")
        pointer = output.blob("latest.json")
        generation = 0
        if pointer.exists():
            pointer.reload()
            generation = pointer.generation
    else:
        import duckdb
        path = str((work / "local.duckdb").resolve())
        os.environ["WAREHOUSE_PATH"] = path
        db = duckdb.connect(path)
        db.execute("create schema if not exists raw")

    for name in COLUMNS:
        raw = work / (name + ".csv")
        url = None
        blob = bronze.blob(f"{name}/fecha_extraccion={day}/source.csv") if project else None
        if blob and blob.exists():
            blob.reload()
            blob.download_to_filename(str(raw))
            url = blob.metadata["source"]
        elif source_dir:
            raw = source_dir / raw.name
        else:
            url = download(name, raw)
        sha = digest(raw)
        staged = work / (name + ".parquet")
        count = prepare(name, raw, staged, day)
        manifest["sources"][name] = {"url": url, "sha256": sha, "rows": count}
        if project:
            if blob.generation is None:
                if not url:
                    raise ValueError("Local input is only supported for offline runs")
                blob.metadata = {"source": url, "sha256": sha}
                blob.upload_from_filename(str(raw), if_generation_match=0)
            if sha != blob.metadata["sha256"]:
                raise ValueError("Source digest mismatch")
            manifest["sources"][name]["generation"] = blob.generation
            config = bq.LoadJobConfig(
                source_format="PARQUET", write_disposition="WRITE_TRUNCATE",
                time_partitioning=bq.TimePartitioning(field="fecha_extraccion"))
            table = f"{project}.raw.{name}${day:%Y%m%d}"
            with staged.open("rb") as stream:
                load = client.load_table_from_file(stream, table, job_config=config)
                load.result()
                if load.output_rows != count:
                    raise ValueError("Incomplete BigQuery load")
        else:
            db.execute(f"create or replace table raw.{name} as select * from read_parquet(?)",
                       [str(staged)])
    if not project:
        db.close()
    billed = transform(day, run, "cloud" if project else "local")
    if project:
        table = f"{project}.features.well_month_{run}"
        columns = client.get_table(table).schema
        types = {"INTEGER": "int64", "FLOAT": "float64", "DATE": "date32", "STRING": "string"}
        if {col.name: types[col.field_type] for col in columns} != SPEC["fields"]:
            raise ValueError("Feature contract mismatch")
        query = client.query(f"select count(*), max(fecha_periodo) from `{table}`",
                             job_config=bq.QueryJobConfig(maximum_bytes_billed=1073741824))
        count, cutoff = next(iter(query.result()))
        billed += query.total_bytes_billed or 0
    else:
        db = duckdb.connect(path)
        count, cutoff = db.execute("select count(*),max(fecha_periodo) from features.well_month").fetchone()
    if count != manifest["sources"]["produccion_no_convencional"]["rows"] or not cutoff:
        raise ValueError("Output grain or cutoff mismatch")
    manifest.update(rows=count, observed_through=str(cutoff), query_bytes_billed=billed,
                    query_usd_before_free_tier=round(billed / 2**40 * 6.25, 6))
    if project:
        prefix = f"v1/{run}/"
        uri = f"gs://{output.name}/{prefix}part-*.parquet"
        job = client.extract_table(table, uri, job_config=bq.ExtractJobConfig(
            destination_format="PARQUET", compression="SNAPPY"))
        job.result()
        files = [f"gs://{output.name}/{b.name}" for b in output.list_blobs(prefix=prefix)
                 if b.name.endswith(".parquet") and b.size]
        if not files or len(files) != sum(job.destination_uri_file_counts):
            raise ValueError("Incomplete export")
        manifest.update(files=files, table=table, seconds=round(time.monotonic() - start, 2))
        record = output.blob(prefix + "manifest.json")
        publish(record, 0, manifest)
        publish(pointer, generation, {"manifest": f"gs://{output.name}/{record.name}"})
    else:
        out = work / run
        out.mkdir()
        db.execute(f"copy features.well_month to '{out}/part-0.parquet' (format parquet)")
        db.close()
        manifest.update(files=[str(out / "part-0.parquet")], seconds=round(time.monotonic() - start, 2))
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
        tmp = work / (run + ".json")
        tmp.write_text(json.dumps({"manifest": str(out / "manifest.json")}))
        tmp.replace(work / "latest.json")
    print(json.dumps(manifest), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("--project")
    args = parser.parse_args()
    if args.project and args.source_dir:
        parser.error("--source-dir is offline only")
    run_pipeline(Path("work"), args.source_dir, args.project)
