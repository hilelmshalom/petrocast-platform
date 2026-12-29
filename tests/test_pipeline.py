import csv
import json
import subprocess
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import pyarrow.parquet as pq
import pytest

from data.history import capture, restore
from data.pipeline import SPEC, publish, run_pipeline
from data.source import COLUMNS, rows


def test_carriage_return_and_invalid_width():
    assert list(rows(StringIO("a,b,c\n1,\r,3\n"), ["a", "c"])) == [{"a": "1", "c": "3"}]
    with pytest.raises(ValueError):
        list(rows(StringIO("a,b\n1\n"), ["a"]))


def test_conditional_publication():
    pointer = Mock()
    publish(pointer, 17, {"manifest": "x"})
    assert pointer.upload_from_string.call_args.kwargs["if_generation_match"] == 17


def fixture(directory, duplicate=False):
    for name, fields in COLUMNS.items():
        with (directory / (name + ".csv")).open("w") as f:
            writer = csv.DictWriter(f, fields, extrasaction="ignore")
            writer.writeheader()
            for pid in [1, 2] + ([2] if duplicate else []):
                writer.writerow(
                    {
                        "idpozo": pid,
                        "sigla": "shared",
                        "mes": 2,
                        "anio": 2024,
                        "prod_pet": 30,
                        "prod_gas": 2,
                        "prod_agua": 0,
                        "tef": 10 if pid == 1 else 0,
                        "coordenadax": -69,
                        "coordenaday": -38,
                    }
                )


def test_rerun_and_failed_publication(tmp_path, monkeypatch):
    monkeypatch.setenv("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")
    work = tmp_path / "work"
    fixture(tmp_path)
    for expected in ["published", "unchanged"]:
        assert run_pipeline(work, tmp_path)["status"] == expected
        pointer = (work / "latest.json").read_text()
        manifest = json.loads(Path(json.loads(pointer)["manifest"]).read_text())
        data = pq.read_table(manifest["files"])
        assert data.column_names == list(SPEC["fields"])
        assert data.num_rows == 2
        assert set(data["tasa_diaria_pet"].to_pylist()) == {3, None}
        assert data["prod_gas_m3"].to_pylist() == [2000, 2000]
        assert data["fecha_periodo"][0].as_py().isoformat() == "2024-02-29"
    fixture(tmp_path, duplicate=True)
    with pytest.raises(subprocess.CalledProcessError):
        run_pipeline(work, tmp_path)
    assert (work / "latest.json").read_text() == pointer

    assert len(list((work / "bronze/observations").glob("*.json"))) == 3
    results = [json.loads(p.read_text())["status"] for p in (work / "runs").glob("*/result.json")]
    assert sorted(results) == ["failed", "published", "unchanged"]


def test_intraday_change_preserves_both_versions(tmp_path):
    fixture(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    day = date(2026, 12, 25)
    first = capture(work, None, tmp_path, "first", day)
    path = tmp_path / "produccion_no_convencional.csv"
    path.write_bytes(path.read_bytes().replace(b",30,", b",31,"))
    second = capture(work, None, tmp_path, "second", day)
    root = work / "bronze"
    assert len(list(root.glob("sources/*/*/source.csv"))) == 3
    for receipt, value in [(first, b",30,"), (second, b",31,")]:
        entry = receipt["sources"]["produccion_no_convencional"]
        assert value in (root / entry["object"]).read_bytes()


def test_failed_capture_has_no_complete_receipt(tmp_path):
    fixture(tmp_path)
    (tmp_path / "produccion_no_convencional.csv").write_bytes(b"invalid\n")
    with pytest.raises(ValueError):
        capture(tmp_path, None, tmp_path, "partial", date.today())
    assert (tmp_path / "bronze/receipts/partial/listado_pozos.json").exists()
    assert not (tmp_path / "bronze/observations/partial.json").exists()


def test_existing_cloud_object_requires_matching_bytes(tmp_path):
    from google.api_core.exceptions import PreconditionFailed

    from data.history import archive
    from data.source import digest

    raw = tmp_path / "test.csv"
    raw.write_bytes(b"production")
    sha = digest(raw)
    bucket = Mock()
    obj = bucket.blob.return_value
    obj.generation = 22
    obj.upload_from_filename.side_effect = PreconditionFailed("exists")
    assert archive(None, bucket, "test", raw, sha)["generation"] == 22
    obj.upload_from_filename.assert_called_once_with(str(raw), if_generation_match=0)
    obj.download_to_filename.assert_called_once_with(str(raw), if_generation_match=22)
    raw.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="digest"):
        archive(None, bucket, "test", raw, sha)


def test_stage_writes_a_complete_observation(monkeypatch):
    from data import stage

    bucket = Mock()
    monkeypatch.setattr(
        stage.storage, "Client", Mock(return_value=Mock(bucket=Mock(return_value=bucket)))
    )
    capture = Mock()
    monkeypatch.setattr(stage, "capture", capture)
    stage.stage("demo")
    _, target, local, observation, day = capture.call_args.args
    assert target is bucket and local is None
    assert observation.startswith(day.strftime("%Y%m%d_"))


def test_lab_rejects_truncated_transfer_before_archiving(tmp_path, monkeypatch):
    from data import lab

    def truncated_response(command, *, stdin, stdout, check):
        assert f"{lab.WEEKLY_IMAGE} - listado_pozos" in command[-1]
        assert lab.ANNUAL_IMAGE not in command[-1]
        stdout.write(json.dumps({"sha256": "0" * 64}).encode() + b"\npartial")

    monkeypatch.setattr(lab.subprocess, "run", truncated_response)
    bucket = Mock()
    with pytest.raises(ValueError, match="transfer digest mismatch"):
        capture(tmp_path, bucket, None, "partial", date.today(), fetch=lab.fetch)
    bucket.blob.assert_not_called()


@pytest.fixture
def staged(tmp_path):
    fixture(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    day = date(2026, 12, 25)
    receipt = capture(work, None, tmp_path, "20261225_abcdef012345", day)
    objects = {}
    for name, entry in receipt["sources"].items():
        entry["generation"] = 42
        objects[entry["object"]] = (tmp_path / f"{name}.csv").read_bytes()

    def blob(key, generation=None):
        if key == f"observations/{receipt['observation_id']}.json":
            return Mock(download_as_bytes=lambda: json.dumps(receipt).encode())
        assert generation == 42
        return Mock(download_to_filename=lambda path: Path(path).write_bytes(objects[key]))

    bucket = Mock(blob=blob)
    return work, bucket, receipt, objects


def test_restore_pins_each_generation_and_rejects_corruption(staged):
    work, bucket, receipt, objects = staged
    day = date(2026, 12, 25)
    assert restore(work, bucket, receipt["observation_id"], day) == receipt
    objects[next(iter(objects))] = b"corrupt"
    with pytest.raises(ValueError, match="digest"):
        restore(work, bucket, receipt["observation_id"], day)


def test_restore_rejects_wrong_row_count(staged):
    work, bucket, receipt, _ = staged
    receipt["sources"]["listado_pozos"]["rows"] += 1
    with pytest.raises(ValueError, match="Bronze count mismatch"):
        restore(work, bucket, receipt["observation_id"], date(2026, 12, 25))


def test_stale_observation_cannot_replace_latest(tmp_path, monkeypatch):
    from data import pipeline

    fixture(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    previous = work / "previous.json"
    previous.write_text(
        json.dumps(
            {"observed_at": "2026-12-27T12:00:00+00:00", "observation_id": "newer"}
        )
    )
    pointer = work / "latest.json"
    pointer.write_text(json.dumps({"manifest": str(previous)}))
    monkeypatch.setattr("data.history.now", lambda: "2026-12-26T12:00:00+00:00")
    monkeypatch.setattr(
        pipeline, "transform", Mock(side_effect=AssertionError("Unexpected build"))
    )
    with pytest.raises(ValueError, match="Refusing stale observation"):
        run_pipeline(work, tmp_path)
    assert json.loads(pointer.read_text())["manifest"] == str(previous)


def test_staged_cloud_build_preserves_capture_date(staged, monkeypatch):
    from types import SimpleNamespace

    from google.cloud import bigquery as bq

    from data import pipeline

    work, bronze, receipt, _ = staged
    output = Mock()
    output.name = "demo-features"
    blobs = {}

    def blob(key):
        if key not in blobs:
            blobs[key] = Mock()
            blobs[key].name = key
        return blobs[key]

    output.blob.side_effect = blob
    blob("latest.json").exists.return_value = False
    client = Mock()
    client.load_table_from_file.return_value.output_rows = 2
    types = {
        "int64": "INTEGER",
        "float64": "FLOAT",
        "date32": "DATE",
        "string": "STRING",
    }
    client.get_table.return_value.schema = [
        bq.SchemaField(name, types[kind]) for name, kind in SPEC["fields"].items()
    ]
    client.query.return_value.result.return_value = [(2, date(2024, 2, 29))]
    client.query.return_value.total_bytes_billed = 0
    client.extract_table.return_value.destination_uri_file_counts = [1]
    shard = blob("staging/run/part-0.parquet")
    shard.size, shard.generation, shard.crc32c = 100, 1, "checksum"
    output.list_blobs.return_value = [shard]
    output.copy_blob.return_value = SimpleNamespace(
        size=100, generation=2, crc32c="checksum"
    )
    monkeypatch.setattr(bq, "Client", Mock(return_value=client))
    monkeypatch.setenv("PROJECT_ID", "demo")
    transform = Mock(return_value=0)
    monkeypatch.setattr(pipeline, "transform", transform)

    run = "20261228_123456abcdef"
    pipeline.build(
        work,
        None,
        "demo",
        receipt["observation_id"],
        0,
        date(2026, 12, 28),
        run,
        bronze,
        output,
    )
    for name in COLUMNS:
        table = pq.read_table(work / f"{name}.parquet")
        assert set(table["fecha_extraccion"].to_pylist()) == {date(2026, 12, 25)}
    transform.assert_called_once_with(date(2026, 12, 25), run, "cloud")
    key = f"v1/{run}/manifest.json"
    manifest = json.loads(blobs[key].upload_from_string.call_args.args[0])
    assert manifest["extracted_on"] == "2026-12-25"
    assert manifest["run"] == run
    pointer = json.loads(blobs["latest.json"].upload_from_string.call_args.args[0])
    assert pointer == {"manifest": f"gs://demo-features/{key}"}
