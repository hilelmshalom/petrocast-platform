import csv
import json
import subprocess
from io import StringIO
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
                writer.writerow(dict(idpozo=pid, sigla="shared", mes=2, anio=2024,
                                     prod_pet=30, prod_gas=2, prod_agua=0, tef=10 if pid == 1 else 0,
                                     coordenadax=-69, coordenaday=-38))


def test_rerun_and_failed_publication(tmp_path, monkeypatch):
    monkeypatch.setenv("DBT_SEND_ANONYMOUS_USAGE_STATS", "false")
    work = tmp_path / "work"
    fixture(tmp_path)
    for _ in range(2):
        run_pipeline(work, tmp_path)
        pointer = (work / "latest.json").read_text()
        manifest = json.loads(open(json.loads(pointer)["manifest"]).read())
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


def test_stage_skips_existing_objects(monkeypatch):
    from data import stage
    run = Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr(stage.subprocess, "run", run)
    stage.stage("demo")
    assert run.call_count == 2
    assert all("describe" in call.args[0] for call in run.call_args_list)
