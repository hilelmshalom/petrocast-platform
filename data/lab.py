"""Fetch one official CSV per foreground SSH session. Only the workstation uses GCP."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from google.cloud import storage
from google.oauth2.credentials import Credentials

from data.source import COLUMNS, digest, download

WEEKLY_IMAGE = "us-central1-docker.pkg.dev/petrocast-hms/petrocast/ingestion@sha256:d71d860f9497b1660614f61efef05415796a32cc32187f6fc8a18cffabf35e73"
ANNUAL_IMAGE = "sha256:1c0367c0298357cd267b22dab80fd329283c3edd0910adcd78b03151274ef8a9"

REMOTE = r"""
set -eu
test "$(hostname -s)" = labo-s004-06
scratch=$(realpath "$HOME/scratch")
work=$(mktemp -d "$scratch/petrocast.XXXXXXXX")
trap 'rmdir "$work"' EXIT
docker run --rm -i --pull=never --cpus=1 --memory=2g \
    --user "$(id -u):$(id -g)" --mount "type=bind,src=$work,dst=/tmp" \
    --entrypoint python \
    {image} - {source}
"""


def bronze_bucket(project):
    """Use the operator's short-lived gcloud token only on the workstation."""
    token = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True)
    client = storage.Client(project=project, credentials=Credentials(token=token.strip()))
    return client.bucket(project + "-bronze")


def fetch(name, path):
    if name not in COLUMNS:
        raise ValueError("Unknown source")
    return _transfer(name, path, WEEKLY_IMAGE)


def fetch_annual(path):
    return _transfer("annual", path, ANNUAL_IMAGE)


def _transfer(name, path, image):
    print(f"Fetching {name} via lab-s004-2", file=sys.stderr)
    command = REMOTE.format(image=image, source=name)
    with Path(__file__).open("rb") as script, TemporaryDirectory(dir=path.parent) as temp:
        response = Path(temp) / "response"
        with response.open("wb") as output:
            subprocess.run(
                ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
                 "lab-s004-2", command],
                stdin=script, stdout=output, check=True,
            )
        with response.open("rb") as stream, path.open("wb") as target:
            header = json.loads(stream.readline(65536))
            shutil.copyfileobj(stream, target)
        if digest(path) != header["sha256"]:
            raise ValueError(f"Lab transfer digest mismatch for {name}")
        keys = ["url", "source_modified_at", "etag"]
        if name == "annual":
            keys.append("resource")
        return {key: header["metadata"][key] for key in keys}


if __name__ == "__main__":
    # Docker reads this module on stdin. stdout carries one JSON line then the raw bytes.
    with TemporaryDirectory() as temp:
        raw = Path(temp) / "source.csv"
        if sys.argv[1] == "annual":
            from data.annual import fetch_annual as download_annual

            metadata = download_annual(raw)
        else:
            metadata = download(sys.argv[1], raw)
        print(json.dumps({"metadata": metadata, "sha256": digest(raw)}), flush=True)
        with raw.open("rb") as source:
            shutil.copyfileobj(source, sys.stdout.buffer)
