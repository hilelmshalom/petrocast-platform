"""Argentina energy catalog: resolve mutable download URLs by dataset and title."""
import csv
import hashlib
from pathlib import Path
from urllib.parse import urlparse

import pyarrow as pa
import pyarrow.parquet as pq
import requests

BASE = "https://datos.energia.gob.ar"
PACKAGE_ID = "e348442a-ba5d-4b02-a0fe-c37d72e7af1a"
CATALOG = BASE + "/api/3/action/package_show?id=" + PACKAGE_ID
TITLES = {
    "listado_pozos": "Listado de pozos cargados por empresas operadoras",
    "produccion_no_convencional": "Producción de Pozos de Gas y Petróleo No Convencional",
}
COMMON = ["idpozo", "sigla", "profundidad", "coordenadax", "coordenaday", "cuenca"]
COLUMNS = {
    "listado_pozos": COMMON + ["formprod"],
    "produccion_no_convencional": COMMON + ["anio", "mes", "prod_pet", "prod_gas", "prod_agua", "tef", "tipoestado", "formacion", "idempresa", "empresa", "idareapermisoconcesion", "areapermisoconcesion", "provincia"],
}


def catalog_resources():
    result = requests.get(CATALOG, timeout=60, allow_redirects=False)
    result.raise_for_status()
    if result.status_code != 200:
        raise ValueError(f"Catalog returned {result.status_code}")
    return result.json()["result"]["resources"]


def download(name, path):
    title = TITLES[name]
    matches = [
        resource
        for resource in catalog_resources()
        if resource["name"].strip().casefold() == title.casefold()
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected one catalog resource for {title!r}, found {len(matches)}"
        )
    return download_csv(matches[0]["url"], path)


def download_csv(url, path):
    if urlparse(url).netloc != urlparse(BASE).netloc or not url.startswith("https://"):
        raise ValueError("Unexpected source host")
    with requests.get(url, stream=True, timeout=180, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError(f"Download returned {response.status_code}")
        tmp = path.with_suffix(".part")
        with tmp.open("wb") as out:
            for chunk in response.iter_content(1024 * 1024):
                out.write(chunk)
        tmp.replace(path)
    return {
        "url": url,
        "source_modified_at": response.headers.get("Last-Modified"),
        "etag": response.headers.get("ETag"),
    }


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rows(stream, columns):
    # The official well inventory contains an isolated CR in a field.
    # Strip it from the parsing stream only. Bronze retains the exact bytes.
    reader = csv.reader((line.replace("\r", "") for line in stream), strict=True)
    header = next(reader)
    if len(set(header)) != len(header):
        raise ValueError("Duplicate CSV column")
    indexes = {key: header.index(key) for key in columns}
    for number, row in enumerate(reader, 2):
        if len(row) != len(header):
            raise ValueError(f"Unexpected CSV width at record {number}")
        yield {key: row[i].strip() or None for key, i in indexes.items()}


def prepare(name, source, output, day):
    cols = COLUMNS[name]
    schema = pa.schema([(key, pa.string()) for key in cols] +
                       [("fecha_extraccion", pa.date32()), ("raw_row_number", pa.int64())])
    count = 0
    batch = []
    with source.open(encoding="utf-8-sig", newline="\n") as stream, pq.ParquetWriter(output, schema) as writer:
        for count, row in enumerate(rows(stream, cols), 1):
            batch.append(dict(row, fecha_extraccion=day, raw_row_number=count))
            if len(batch) >= 20000:
                writer.write_table(pa.Table.from_pylist(batch, schema=schema))
                batch.clear()
        if batch:
            writer.write_table(pa.Table.from_pylist(batch, schema=schema))
    if not count:
        raise ValueError(f"Empty source: {name}")
    return count
