import csv
import json
import subprocess
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import pyarrow.parquet as pq
import pytest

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
    from datetime import date

    from data.history import capture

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
    from datetime import date

    from data.history import capture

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
    from datetime import date

    from data import lab
    from data.history import capture

    def truncated_response(command, *, stdin, stdout, check):
        stdout.write(json.dumps({"sha256": "0" * 64}).encode() + b"\npartial")

    monkeypatch.setattr(lab.subprocess, "run", truncated_response)
    bucket = Mock()
    with pytest.raises(ValueError, match="transfer digest mismatch"):
        capture(tmp_path, bucket, None, "partial", date.today(), fetch=lab.fetch)
    bucket.blob.assert_not_called()


def test_restore_pins_each_generation_and_rejects_corruption(tmp_path):
    from datetime import date

    from data.history import capture, restore

    fixture(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    day = date(2026, 12, 25)
    receipt = capture(work, None, tmp_path, "test", day)
    objects = {}
    for name, entry in receipt["sources"].items():
        entry["generation"] = 42
        objects[entry["object"]] = (tmp_path / f"{name}.csv").read_bytes()

    def blob(key, generation=None):
        if key == "observations/test.json":
            return Mock(download_as_bytes=lambda: json.dumps(receipt).encode())
        assert generation == 42
        return Mock(download_to_filename=lambda path: Path(path).write_bytes(objects[key]))

    bucket = Mock(blob=blob)
    assert restore(work, bucket, "test", day) == receipt
    objects[next(iter(objects))] = b"corrupt"
    with pytest.raises(ValueError, match="digest"):
        restore(work, bucket, "test", day)
