"""Immutable source objects and extraction receipts for local and GCS builds."""

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from importlib.metadata import distributions

from google.api_core.exceptions import PreconditionFailed

from data.source import COLUMNS, digest, download, prepare


def now():
    return datetime.now(UTC).isoformat()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def publish(pointer, generation, manifest):
    pointer.upload_from_string(
        json.dumps(manifest), content_type="application/json", if_generation_match=generation
    )


def record(root, bucket, key, payload):
    if bucket:
        publish(bucket.blob(key), 0, payload)
    else:
        target = root / key
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x") as stream:
            json.dump(payload, stream, indent=2)


def archive(root, bucket, name, path, sha):
    key = f"sources/{name}/sha256={sha}/source.csv"
    if bucket:
        obj = bucket.blob(key)
        try:
            obj.upload_from_filename(str(path), if_generation_match=0)
        except PreconditionFailed:
            obj.reload()
            # Check existing bytes before trusting an object named by digest.
            obj.download_to_filename(str(path), if_generation_match=obj.generation)
            if digest(path) != sha:
                raise ValueError("Bronze digest mismatch")
        return {"object": key, "generation": obj.generation}
    target = root / key
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        import shutil
        import tempfile

        with tempfile.NamedTemporaryFile(dir=target.parent) as tmp, path.open("rb") as src:
            shutil.copyfileobj(src, tmp)
            tmp.flush()
            os.link(tmp.name, target)
    if digest(target) != sha:
        raise ValueError("Bronze digest mismatch")
    return {"object": key}


def capture(work, bucket, source_dir, observation, day, *, fetch=download):
    root = work / "bronze"
    sources = {}
    for name in COLUMNS:
        raw = (source_dir or work) / (name + ".csv")
        metadata = {"url": None, "source_modified_at": None} if source_dir else fetch(name, raw)
        observed = now()
        sha = digest(raw)
        ref = archive(root, bucket, name, raw, sha)
        entry = dict(ref, sha256=sha, observed_at=observed, **metadata)
        record(root, bucket, f"receipts/{observation}/{name}.json", entry)
        entry["rows"] = prepare(name, raw, work / (name + ".parquet"), day)
        sources[name] = entry
    result = {"observation_id": observation, "observed_at": now(), "sources": sources}
    record(root, bucket, f"observations/{observation}.json", result)
    return result


def restore(work, bucket, observation, day):
    result = json.loads(bucket.blob(f"observations/{observation}.json").download_as_bytes())
    if result["observation_id"] != observation or set(result["sources"]) != set(COLUMNS):
        raise ValueError("Incomplete observation")
    for name, entry in result["sources"].items():
        raw = work / (name + ".csv")
        obj = bucket.blob(entry["object"], generation=entry["generation"])
        obj.download_to_filename(str(raw))
        if digest(raw) != entry["sha256"]:
            raise ValueError("Bronze digest mismatch")
        if prepare(name, raw, work / (name + ".parquet"), day) != entry["rows"]:
            raise ValueError("Bronze count mismatch")
    return result


def provenance(root, sources):
    files = [root / "requirements.txt", root / "Dockerfile"]
    files.extend((root / "data").glob("*.py"))
    dbt = root / "data/dbt"
    files.extend(dbt.glob("*.yml"))
    for directory in ("models", "tests", "macros"):
        files.extend(p for p in (dbt / directory).rglob("*") if p.is_file())
    revision = os.getenv("REVISION")
    if not revision:
        git = subprocess.run(
            ["git", "rev-parse", "HEAD"], check=False, cwd=root, capture_output=True, text=True
        )
        revision = git.stdout.strip() or "local"
    dependencies = {d.metadata["Name"]: d.version for d in distributions()}
    return {
        "revision": revision,
        "runtime": sys.version.split()[0],
        "dependencies": dependencies,
        "image": os.getenv("PIPELINE_IMAGE"),
        "contract_sha256": digest(root / "contracts/well_month_v1.json"),
        "pipeline_sha256": fingerprint({str(p.relative_to(root)): digest(p) for p in files}),
        "source_version": fingerprint({k: v["sha256"] for k, v in sources.items()}),
    }
