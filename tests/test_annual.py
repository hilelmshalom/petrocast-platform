import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from data import annual, source


def csv_bytes(year=annual.YEAR):
    return (
        ",".join(annual.FIELDS)
        + "\n"
        + ",".join(str(year) if key == "anio" else "1" for key in annual.FIELDS)
        + "\n"
    ).encode()


@pytest.fixture
def resource(monkeypatch):
    item = {
        "id": annual.RESOURCE_ID,
        "name": annual.TITLE.replace("-", "\x96"),
        "package_id": source.PACKAGE_ID,
        "format": "CSV",
        "url": f"{source.BASE}/dataset/{source.PACKAGE_ID}/resource/{annual.RESOURCE_ID}/download/2026.csv",
    }
    monkeypatch.setattr(annual, "catalog_resources", lambda: [item])
    return item


@pytest.fixture
def download(monkeypatch):
    def fetch(url, path):
        path.write_bytes(csv_bytes())
        return {"url": url, "etag": "v1", "source_modified_at": None}

    download_csv = Mock(side_effect=fetch)
    monkeypatch.setattr(annual, "download_csv", download_csv)
    return download_csv


def test_annual_pins_resource_and_refreshes_url(
    resource, download, monkeypatch, tmp_path
):
    other = dict(resource, id="another-id", url="https://example.org/other.csv")
    monkeypatch.setattr(annual, "catalog_resources", lambda: [other, resource])
    root = tmp_path / "bronze"
    first = annual.capture(tmp_path, root)
    resource["url"] = resource["url"].replace("2026.csv", "2026_185.csv")
    second = annual.capture(tmp_path, root)
    entry = second["sources"][annual.NAME]
    assert entry["url"] == resource["url"]
    assert first["sources"][annual.NAME]["url"] != entry["url"]
    assert entry["resource_id"] == annual.RESOURCE_ID
    assert entry["year"] == 2026 and entry["rows"] == 1
    assert entry["bytes"] == len(csv_bytes())
    assert first["observation_id"] != second["observation_id"]
    assert len(list(root.glob("sources/*/*/source.csv"))) == 1
    assert not (root / "observations").exists()
    assert set(source.COLUMNS) == {"listado_pozos", "produccion_no_convencional"}
    monkeypatch.setattr(annual, "catalog_resources", Mock(side_effect=AssertionError))
    assert annual.replay(tmp_path, root, first["observation_id"]) == first
    assert download.call_count == 2
    (root / entry["object"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        annual.replay(tmp_path, root, second["observation_id"])


@pytest.mark.parametrize("count", [0, 2])
def test_annual_missing_or_duplicate_resource(
    resource, download, monkeypatch, tmp_path, count
):
    monkeypatch.setattr(annual, "catalog_resources", lambda: [resource] * count)
    with pytest.raises(ValueError, match=f"found {count}"):
        annual.capture(tmp_path, tmp_path)
    download.assert_not_called()
    assert not (tmp_path / "annual/observations").exists()
    assert len(list(tmp_path.glob("annual/failures/*.json"))) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"format": "XLSX"},
        {"package_id": "other"},
        {"url": source.BASE + "/another-variant.csv"},
        {"name": annual.TITLE + " (DDJJ abiertas y cerradas)"},
        {"name": annual.TITLE.replace("2026", "2025")},
    ],
)
def test_annual_rejects_unexpected_variant(resource, download, tmp_path, change):
    resource.update(change)
    with pytest.raises(ValueError, match="variant"):
        annual.capture(tmp_path, tmp_path)
    download.assert_not_called()


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"bad,headers\n1,2\n",
        csv_bytes().splitlines()[0],
        csv_bytes() + b"truncated\n",
        csv_bytes(2025),
    ],
)
def test_invalid_csv_preserves_bytes_without_complete_observation(
    resource, download, tmp_path, payload
):
    def invalid_download(url, path):
        path.write_bytes(payload)
        return {"url": url}

    download.side_effect = invalid_download
    with pytest.raises(ValueError):
        annual.capture(tmp_path, tmp_path)
    (receipt,) = tmp_path.glob("receipts/*/*.json")
    assert (
        tmp_path / json.loads(receipt.read_text())["object"]
    ).read_bytes() == payload
    assert not (tmp_path / "annual/observations").exists()


def test_short_file_ending_on_valid_row_is_rejected(resource, download, tmp_path):
    resource["size"] = len(csv_bytes()) + 20
    with pytest.raises(ValueError, match="size"):
        annual.capture(tmp_path, tmp_path)
    assert not (tmp_path / "annual/observations").exists()


def test_dry_run_never_uses_cloud(resource, download, monkeypatch, capsys):
    client = Mock()
    monkeypatch.setattr(annual.storage, "Client", client)
    monkeypatch.setattr("sys.argv", ["data.annual", "--dry-run"])
    annual.main()
    client.assert_not_called()
    assert json.loads(capsys.readouterr().out)["sources"][annual.NAME]["rows"] == 1
    assert not download.call_args.args[1].exists()


def test_cloud_capture_and_replay_pin_generation(resource, download, tmp_path):
    bucket = Mock()
    objects = {}

    def blob(key, generation=None):
        obj = Mock(generation=17)
        if key.startswith("sources/"):
            if generation is None:

                def upload(path, *, if_generation_match):
                    assert if_generation_match == 0
                    objects[key] = Path(path).read_bytes()

                obj.upload_from_filename.side_effect = upload
            else:
                assert generation == 17
                obj.download_to_filename.side_effect = lambda path: Path(
                    path
                ).write_bytes(objects[key])
        else:

            def save(data, **kwargs):
                assert kwargs["if_generation_match"] == 0
                objects[key] = data.encode()

            obj.upload_from_string.side_effect = save
            obj.download_as_bytes.side_effect = lambda: objects[key]
        return obj

    bucket.blob.side_effect = blob
    result = annual.capture(tmp_path, None, bucket)
    observation = result["observation_id"]
    assert annual.replay(tmp_path, None, observation, bucket) == result
    assert download.call_count == 1
    assert f"observations/{observation}.json" not in objects
    result["sources"][annual.NAME]["rows"] += 1
    objects[f"annual/observations/{observation}.json"] = json.dumps(result).encode()
    with pytest.raises(ValueError, match="count"):
        annual.replay(tmp_path, None, observation, bucket)


def test_lab_annual_dry_run(resource, capsys, monkeypatch):
    import hashlib

    from data import lab

    def response(command, *, stdin, stdout, check):
        assert command[-2] == "lab-s004-2"
        assert f"{lab.ANNUAL_IMAGE} - annual" in command[-1]
        assert lab.WEEKLY_IMAGE not in command[-1]
        payload = csv_bytes()
        metadata = {
            "resource": resource,
            "url": resource["url"],
            "source_modified_at": None,
            "etag": "v1",
        }
        header = {"sha256": hashlib.sha256(payload).hexdigest(), "metadata": metadata}
        stdout.write(json.dumps(header).encode() + b"\n" + payload)

    def unexpected(*args, **kwargs):
        pytest.fail("Lab dry run must not use cloud credentials or the local catalog")

    monkeypatch.setattr(lab.subprocess, "run", response)
    monkeypatch.setattr(lab, "bronze_bucket", unexpected)
    monkeypatch.setattr(annual.storage, "Client", unexpected)
    monkeypatch.setattr(annual, "catalog_resources", unexpected)
    monkeypatch.setattr("sys.argv", ["data.annual", "--lab", "--dry-run"])
    annual.main()
    entry = json.loads(capsys.readouterr().out)["sources"][annual.NAME]
    assert entry["rows"] == 1
    assert entry["resource_id"] == annual.RESOURCE_ID
    assert entry["url"] == resource["url"]


@pytest.mark.parametrize("change", ["resource", "url"])
def test_lab_rechecks_resource_before_archive(resource, tmp_path, change):
    metadata = {"resource": resource, "url": resource["url"]}
    if change == "resource":
        resource["id"] = "different"
    else:
        metadata["url"] = resource["url"] + ".other"
    with pytest.raises(ValueError, match="variant|URL"):
        annual.capture(tmp_path, tmp_path, fetch=Mock(return_value=metadata))
    assert not (tmp_path / "sources").exists()


def test_lab_replay_is_rejected_before_ssh(monkeypatch):
    from data import lab

    fetch = Mock()
    monkeypatch.setattr(lab, "fetch_annual", fetch)
    monkeypatch.setattr(
        "sys.argv", ["data.annual", "--lab", "--local", "work", "--replay", "example"]
    )
    with pytest.raises(SystemExit) as exc:
        annual.main()
    assert exc.value.code == 2
    fetch.assert_not_called()
