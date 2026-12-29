"""Supervised direct transfers between a lab node and PetroCast Cloud Storage."""

import argparse
import json
import shlex
import subprocess
from pathlib import Path


HOSTS = {"06": "lab-s004-2", "14": "lab-s004"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node", choices=HOSTS)
    parser.add_argument("action", choices=["get", "put"])
    parser.add_argument("bucket", choices=["bronze", "features", "research"])
    parser.add_argument("key", help="Object name relative to the bucket")
    parser.add_argument("path", help="File relative to ~/scratch/petrocast")
    args = parser.parse_args()
    if args.action == "put" and args.bucket == "features":
        parser.error("Features are read-only")
    identity = "ingestion" if args.bucket == "bronze" else "research"
    token = subprocess.check_output([
        "gcloud", "auth", "print-access-token", "--lifetime=600s",
        f"--impersonate-service-account=petrocast-{identity}@petrocast-hms.iam.gserviceaccount.com",
    ], text=True).strip()
    script = Path(__file__).with_name("lab_transfer.py").read_text()
    command = (
        'umask 077 && export UV_CACHE_DIR="$HOME/scratch/petrocast/cache/uv" && '
        'uv run --no-project --python /usr/bin/python3 --with google-cloud-storage==3.1.1 '
        "python -c " + shlex.quote(script)
    )
    subprocess.run(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ForwardAgent=no",
         "-o", "ConnectTimeout=15", HOSTS[args.node], command],
        input=json.dumps(dict(vars(args), token=token)), text=True, check=True,
    )


if __name__ == "__main__":
    main()
