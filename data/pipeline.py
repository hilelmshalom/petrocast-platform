"""One isolated dbt build per run. Only validated exports advance latest.json."""

import argparse
import json
import os
import re
import subprocess
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from data.history import capture, fingerprint, now, provenance, publish, record, restore
from data.source import COLUMNS, digest

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "data/dbt"
SPEC = json.loads((ROOT / "contracts/well_month_v1.json").read_text())
REGION = "us-central1"


def transform(day, run, target):
    variables = json.dumps({"day": str(day), "run_key": run})
    subprocess.run(
        [
            "dbt",
            "build",
            "--project-dir",
            str(DBT),
            "--profiles-dir",
            str(DBT),
            "--target",
            target,
            "--vars",
            variables,
        ],
        check=True,
    )
    results = json.loads((DBT / "target/run_results.json").read_text())["results"]
    if not any(r["unique_id"].startswith("test.petrocast.blocking") for r in results) or any(
        r["status"] not in {"pass", "success"} for r in results
    ):
        raise ValueError("Incomplete dbt build")
    return sum(r["adapter_response"].get("bytes_billed") or 0 for r in results)


def run_pipeline(work, source_dir, project=None, observation=None):
    start = time.monotonic()
    day = datetime.now(UTC).date()
    run = day.strftime("%Y%m%d") + "_" + uuid.uuid4().hex[:12]
    work.mkdir(exist_ok=True, parents=True)
    bronze = output = None
    if project:
        from google.cloud import storage

        gcs = storage.Client(project=project)
        bronze = gcs.bucket(project + "-bronze")
        output = gcs.bucket(project + "-features")
    status = {"run": run, "observation_id": observation or run, "started_at": now()}
    record(work, output, f"runs/{run}/started.json", status)
    try:
        result = build(work, source_dir, project, observation, start, day, run, bronze, output)
        status.update(result)
        return result
    except Exception as exc:
        status.update(status="failed", error=type(exc).__name__)
        raise
    finally:
        status.update(finished_at=now())
        print(json.dumps(status), flush=True)
        record(work, output, f"runs/{run}/result.json", status)


def build(work, source_dir, project, observation, start, day, run, bronze, output):
    previous = {}
    generation = 0
    if project:
        from google.cloud import bigquery as bq

        os.environ["PROJECT_ID"] = project
        pointer = output.blob("latest.json")
        if pointer.exists():
            pointer.reload()
            generation = pointer.generation
            uri = json.loads(pointer.download_as_bytes(if_generation_match=generation))["manifest"]
            previous = json.loads(
                output.blob(uri.removeprefix(f"gs://{output.name}/")).download_as_bytes()
            )
    elif (work / "latest.json").exists():
        path = json.loads((work / "latest.json").read_text())["manifest"]
        previous = json.loads(Path(path).read_text())

    if observation:
        if not project or not re.fullmatch(r"[0-9]{8}_[a-f0-9]{12}", observation):
            raise ValueError("Expected a staged cloud observation ID")
        # Staged observations keep their UTC capture date across later builds.
        day = datetime.strptime(observation[:8], "%Y%m%d").date()
        receipt = restore(work, bronze, observation, day)
    else:
        receipt = capture(work, bronze, source_dir, run, day)
    meta = provenance(ROOT, receipt["sources"])
    version = fingerprint({k: v for k, v in meta.items() if k not in ("revision", "image")})
    if (
        previous.get("observed_at", "") >= receipt["observed_at"]
        and previous.get("observation_id") != receipt["observation_id"]
    ):
        raise ValueError("Refusing stale observation")
    if previous.get("dataset_version") == version:
        return {"status": "unchanged", "dataset_version": version, "published_run": previous["run"]}

    manifest = dict(
        **receipt,
        **meta,
        dataset_version=version,
        previous_run=previous.get("run"),
        schema_version=SPEC["version"],
        run=run,
        extracted_on=str(day),
    )
    if project:
        client = bq.Client(project=project, location=REGION)
    else:
        import duckdb

        path = str((work / "local.duckdb").resolve())
        os.environ["WAREHOUSE_PATH"] = path
        db = duckdb.connect(path)
        db.execute("create schema if not exists raw")
    for name in COLUMNS:
        staged = work / (name + ".parquet")
        count = manifest["sources"][name]["rows"]
        if project:
            config = bq.LoadJobConfig(source_format="PARQUET", write_disposition="WRITE_EMPTY")
            table = f"{project}.raw.{name}_{run}"
            with staged.open("rb") as stream:
                load = client.load_table_from_file(stream, table, job_config=config)
                load.result()
                if load.output_rows != count:
                    raise ValueError("Incomplete BigQuery load")
            loaded = client.get_table(table)
            loaded.expires = datetime.now(UTC) + timedelta(days=30)
            client.update_table(loaded, ["expires"])
        else:
            db.execute(
                f"create or replace table raw.{name} as select * from read_parquet(?)", [str(staged)]
            )
    if not project:
        db.close()
    billed = transform(day, run, "cloud" if project else "local")
    if project:
        table = f"{project}.features.well_month_{run}"
        columns = client.get_table(table).schema
        types = {"INTEGER": "int64", "FLOAT": "float64", "DATE": "date32", "STRING": "string"}
        if {col.name: types[col.field_type] for col in columns} != SPEC["fields"]:
            raise ValueError("Feature contract mismatch")
        query = client.query(
            f"select count(*), max(fecha_periodo) from `{table}`",
            job_config=bq.QueryJobConfig(maximum_bytes_billed=1073741824),
        )
        count, cutoff = next(iter(query.result()))
        billed += query.total_bytes_billed or 0
    else:
        db = duckdb.connect(path)
        count, cutoff = db.execute(
            "select count(*),max(fecha_periodo) from features.well_month"
        ).fetchone()
    if count != manifest["sources"]["produccion_no_convencional"]["rows"] or not cutoff:
        raise ValueError("Output grain or cutoff mismatch")
    manifest.update(
        rows=count,
        observed_through=str(cutoff),
        query_bytes_billed=billed,
        query_usd_before_free_tier=round(billed / 2**40 * 6.25, 6),
    )
    if project:
        publish_cloud(client, table, output, pointer, generation, manifest, start)
    else:
        publish_local(db, work, manifest, start)
    return {
        "status": "published",
        "dataset_version": version,
        "published_run": run,
        "published_at": now(),
        "query_bytes_billed": billed,
        "rows": count,
        "query_usd_before_free_tier": manifest["query_usd_before_free_tier"],
    }


def publish_cloud(client, table, output, pointer, generation, manifest, start):
    from google.cloud import bigquery as bq

    run = manifest["run"]
    prefix = f"staging/{run}/"
    uri = f"gs://{output.name}/{prefix}part-*.parquet"
    job = client.extract_table(
        table,
        uri,
        job_config=bq.ExtractJobConfig(
            destination_format="PARQUET", compression="SNAPPY"
        ),
    )
    job.result()
    files = [
        f"gs://{output.name}/{b.name}"
        for b in output.list_blobs(prefix=prefix)
        if b.name.endswith(".parquet") and b.size
    ]
    if not files or len(files) != sum(job.destination_uri_file_counts):
        raise ValueError("Incomplete export")
    shards = {}
    for uri in sorted(files):
        blob = output.blob(uri.removeprefix(f"gs://{output.name}/"))
        blob.reload()
        dest = f"v1/{run}/{blob.name.split('/')[-1]}"
        copied = output.copy_blob(
            blob,
            output,
            dest,
            if_generation_match=0,
            if_source_generation_match=blob.generation,
        )
        if not copied.crc32c or copied.crc32c != blob.crc32c:
            raise ValueError("Export checksum mismatch")
        shards[f"gs://{output.name}/{dest}"] = {
            "generation": copied.generation,
            "crc32c": copied.crc32c,
            "size": copied.size,
        }
        blob.delete(if_generation_match=blob.generation)
    prefix = f"v1/{run}/"
    manifest.update(
        files=list(shards),
        shards=shards,
        table=table,
        processed_at=now(),
        seconds=round(time.monotonic() - start, 2),
    )
    manifest_blob = output.blob(prefix + "manifest.json")
    publish(manifest_blob, 0, manifest)
    publish(
        pointer, generation, {"manifest": f"gs://{output.name}/{manifest_blob.name}"}
    )


def publish_local(db, work, manifest, start):
    run = manifest["run"]
    out = work / run
    out.mkdir()
    db.execute(f"copy features.well_month to '{out}/part-0.parquet' (format parquet)")
    db.close()
    shard = out / "part-0.parquet"
    manifest.update(
        files=[str(shard)],
        shards={str(shard): {"sha256": digest(shard)}},
        processed_at=now(),
        seconds=round(time.monotonic() - start, 2),
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    tmp = work / (run + ".json")
    tmp.write_text(json.dumps({"manifest": str(out / "manifest.json")}))
    tmp.replace(work / "latest.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("--project")
    args = parser.parse_args()
    if args.project and args.source_dir:
        parser.error("--source-dir is offline only")
    run_pipeline(Path("work"), args.source_dir, args.project, os.getenv("OBSERVATION_ID"))
