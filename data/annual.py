"""Capture or verify the independent Capítulo IV 2026 Bronze observation."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from google.cloud import storage

from data.history import archive, now, record
from data.source import BASE, PACKAGE_ID, catalog_resources, digest, download_csv, rows

YEAR = 2026
RESOURCE_ID = "15d02fdf-4399-4409-9b77-b9cc3a02bce2"
NAME = f"produccion_anual_{YEAR}"
# CKAN sometimes renders the dash as the Windows-1252 control character.
TITLE = f"Producción de Pozos de Gas y Petróleo - {YEAR}"
FIELDS = [
    "anio",
    "mes",
    "idpozo",
    "idempresa",
    "idareapermisoconcesion",
    "idareayacimiento",
    "tipo_de_recurso",
    "sub_tipo_recurso",
    "prod_pet",
    "prod_gas",
    "prod_agua",
    "tef",
    "cuenca",
    "provincia",
]


def check_resource(item):
    title = re.sub(r"\s*[-–—\x96]\s*", " - ", item["name"].strip())
    prefix = f"{BASE}/dataset/{PACKAGE_ID}/resource/{RESOURCE_ID}/download/"
    if (
        item["id"] != RESOURCE_ID
        or item["package_id"] != PACKAGE_ID
        or item["format"].upper() != "CSV"
        or title.casefold() != TITLE.casefold()
        or not item["url"].startswith(prefix)
    ):
        raise ValueError("Unexpected annual package, format or filing variant")


def fetch_annual(path):
    matches = [item for item in catalog_resources() if item["id"] == RESOURCE_ID]
    if len(matches) != 1:
        raise ValueError(
            f"Expected one annual resource {RESOURCE_ID}, found {len(matches)}"
        )
    item = matches[0]
    check_resource(item)
    metadata = download_csv(item["url"], path)
    # Forward only the catalog fields needed for workstation validation.
    metadata["resource"] = {
        key: item.get(key)
        for key in ("id", "package_id", "format", "name", "url", "size")
    }
    return metadata


def validate(path):
    count = 0
    with path.open(encoding="utf-8-sig", newline="\n") as stream:
        if not path.stat().st_size:
            raise ValueError("Empty annual CSV")
        for count, row in enumerate(rows(stream, FIELDS), 1):
            if row["anio"] != str(YEAR):
                raise ValueError(f"Unexpected year at record {count + 1}")
    if not count:
        raise ValueError("Empty annual CSV")
    return count


def capture(work, root, bucket=None, *, fetch=fetch_annual):
    observation = datetime.now(UTC).strftime("%Y%m%d_") + uuid4().hex[:12]
    path = work / "annual.csv"
    try:
        metadata = fetch(path)
        item = metadata.pop("resource")
        check_resource(item)
        if metadata["url"] != item["url"]:
            raise ValueError("Annual download URL differs from catalog")
        observed = now()
        sha = digest(path)
        ref = archive(root, bucket, NAME, path, sha)
        entry = dict(
            ref,
            **metadata,
            sha256=sha,
            observed_at=observed,
            bytes=path.stat().st_size,
            package_id=PACKAGE_ID,
            resource_id=RESOURCE_ID,
            title=item["name"],
            year=YEAR,
            variant="annual",
        )
        record(root, bucket, f"receipts/{observation}/{NAME}.json", entry)
        if item.get("size") is not None and int(item["size"]) != entry["bytes"]:
            raise ValueError("Annual CSV size differs from catalog")
        entry["rows"] = validate(path)
        result = {
            "observation_id": observation,
            "observed_at": now(),
            "sources": {NAME: entry},
        }
        record(root, bucket, f"annual/observations/{observation}.json", result)
        return result
    except Exception as exc:
        record(
            root,
            bucket,
            f"annual/failures/{observation}.json",
            {"at": now(), "error": type(exc).__name__},
        )
        raise


def replay(work, root, observation, bucket=None):
    if not re.fullmatch(r"[0-9]{8}_[0-9a-f]{12}", observation):
        raise ValueError("Invalid annual observation ID")
    key = f"annual/observations/{observation}.json"
    result = json.loads(
        bucket.blob(key).download_as_bytes() if bucket else (root / key).read_bytes()
    )
    if result["observation_id"] != observation or set(result["sources"]) != {NAME}:
        raise ValueError("Incomplete annual observation")
    entry = result["sources"][NAME]
    sha = entry["sha256"]
    if (
        entry["resource_id"] != RESOURCE_ID
        or entry["package_id"] != PACKAGE_ID
        or entry["year"] != YEAR
        or entry["variant"] != "annual"
        or not re.fullmatch(r"[a-f0-9]{64}", sha)
        or entry["object"] != f"sources/{NAME}/sha256={sha}/source.csv"
    ):
        raise ValueError("Unexpected annual source")
    if bucket:
        if not entry.get("generation"):
            raise ValueError("Missing annual Bronze generation")
        path = work / "annual.csv"
        bucket.blob(
            entry["object"], generation=entry["generation"]
        ).download_to_filename(str(path))
    else:
        path = root / entry["object"]
    if digest(path) != sha:
        raise ValueError("Annual Bronze digest mismatch")
    if validate(path) != entry["rows"]:
        raise ValueError("Annual Bronze count mismatch")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--dry-run", action="store_true", help="Use temporary storage only"
    )
    mode.add_argument("--local", type=Path, help="Local Bronze directory")
    mode.add_argument("--project", help="Use the project's Bronze bucket via ADC")
    parser.add_argument(
        "--replay", metavar="ID", help="Verify a prior capture without fetching CKAN"
    )
    if Path(__file__).with_name("lab.py").is_file():
        parser.add_argument(
            "--lab", action="store_true", help="Download on lab-s004-2 via SSH"
        )
    parser.set_defaults(lab=False)
    args = parser.parse_args()
    if args.replay and (args.dry_run or args.lab):
        parser.error("--replay requires --local or --project without --lab")
    fetch = fetch_annual
    bucket = None
    if args.lab:
        from data import lab

        fetch = lab.fetch_annual
        if args.project:
            bucket = lab.bronze_bucket(args.project)
    elif args.project:
        bucket = storage.Client(project=args.project).bucket(args.project + "-bronze")
    with TemporaryDirectory() as temp:
        work = Path(temp)
        root = args.local or work / "bronze"
        if args.replay:
            result = replay(work, root, args.replay, bucket)
        else:
            result = capture(work, root, bucket, fetch=fetch)
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
