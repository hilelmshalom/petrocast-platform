from unittest.mock import MagicMock

import pytest

from data import source


def catalog(monkeypatch, urls):
    response = MagicMock(status_code=200)
    resources = [{"name": source.TITLES["listado_pozos"], "url": url} for url in urls]
    response.json.return_value = {"result": {"resources": resources}}
    get = MagicMock(return_value=response)
    monkeypatch.setattr(source.requests, "get", get)
    return get


@pytest.mark.parametrize("count", [0, 2])
def test_catalog_reports_title_and_match_count(monkeypatch, tmp_path, count):
    catalog(monkeypatch, [source.BASE + "/wells.csv"] * count)
    with pytest.raises(ValueError) as error:
        source.download("listado_pozos", tmp_path / "wells.csv")
    assert source.TITLES["listado_pozos"] in str(error.value)
    assert f"found {count}" in str(error.value)


@pytest.mark.parametrize(
    "url", ["https://example.org/wells.csv", "http://datos.energia.gob.ar/wells.csv"]
)
def test_download_requires_official_https_host(monkeypatch, tmp_path, url):
    get = catalog(monkeypatch, [url])
    with pytest.raises(ValueError, match="Unexpected source host"):
        source.download("listado_pozos", tmp_path / "wells.csv")
    assert get.call_count == 1


@pytest.mark.parametrize("redirect_catalog", [True, False])
def test_redirects_are_never_followed(monkeypatch, tmp_path, redirect_catalog):
    get = catalog(monkeypatch, [source.BASE + "/wells.csv"])
    if redirect_catalog:
        get.return_value.status_code = 302
    else:
        get.return_value.__enter__.return_value.status_code = 302
    path = tmp_path / "wells.csv"
    with pytest.raises(ValueError, match="returned 302"):
        source.download("listado_pozos", path)
    assert get.call_count == (1 if redirect_catalog else 2)
    for call in get.call_args_list:
        assert call.kwargs["allow_redirects"] is False
    assert not path.exists()
