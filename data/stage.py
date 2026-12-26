"""Capture a complete Bronze observation or verify ingestion in temporary storage."""

import argparse
import json
import platform
import socket
import ssl
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlparse
from uuid import uuid4

import requests
from google.cloud import storage

from data.history import capture, now, record
from data.source import CATALOG, download


def check_connection():
    host = urlparse(CATALOG).hostname
    print(platform.freedesktop_os_release()["PRETTY_NAME"], platform.python_version(), requests.__version__)
    start = monotonic()
    print(f"DNS {host} {socket.gethostbyname(host)}")
    context = ssl.create_default_context(cafile=requests.certs.where())
    with socket.create_connection((host, 443), timeout=20) as sock:
        print(f"TCP connected after {monotonic() - start:.2f}s")
        with context.wrap_socket(sock, server_hostname=host) as tls:
            print(f"TLS {tls.version()} after {monotonic() - start:.2f}s")


def stage(project, *, lab=False):
    start = monotonic()
    fetch = download
    bucket = None
    if lab:
        from data import lab as lab_source

        fetch = lab_source.fetch
        if project:
            bucket = lab_source.bronze_bucket(project)
    elif project:
        bucket = storage.Client(project=project).bucket(project + "-bronze")
    else:
        try:
            check_connection()
        except OSError as exc:
            print(f"Connection check failed after {monotonic() - start:.2f}s: {exc}")
            # Exercise the real HTTP client even if the separate socket check fails.
    day = datetime.now(UTC).date()
    observation = day.strftime("%Y%m%d") + "_" + uuid4().hex[:12]
    try:
        with TemporaryDirectory() as temp:
            result = capture(Path(temp), bucket, None, observation, day, fetch=fetch)
            if not project:
                for name, source in result["sources"].items():
                    source["bytes"] = (Path(temp) / f"{name}.csv").stat().st_size
                print(json.dumps(result))
                print(f"Validated in {monotonic() - start:.2f}s")
    except Exception as exc:
        if bucket:
            record(None, bucket, f"failures/{observation}.json", {"at": now(), "error": type(exc).__name__})
        else:
            print(f"Ingestion failed after {monotonic() - start:.2f}s: {exc}")
        raise
    if project:
        print(observation)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--project", help="Upload to the project's Bronze bucket")
    mode.add_argument("--dry-run", action="store_true", help="Validate both CSVs without cloud credentials or uploads")
    if Path(__file__).with_name("lab.py").is_file():
        parser.add_argument("--lab", action="store_true", help="Fetch via supervised SSH to lab-s004-2 from WSL")
    parser.set_defaults(lab=False)
    args = parser.parse_args()
    stage(args.project, lab=args.lab)
