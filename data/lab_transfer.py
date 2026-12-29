"""Executed on the selected node over SSH. Read one request from stdin."""

import hashlib
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

from google.cloud import storage
from google.oauth2.credentials import Credentials


def transfer(request):
    node = socket.gethostname().split(".")[0]
    if node != "labo-s004-" + request["node"]:
        raise RuntimeError("Unexpected SSH node")
    root = (Path.home() / "scratch" / "petrocast").resolve(strict=True)
    path = (root / request["path"]).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Expected a path inside the node's PetroCast scratch")
    client = storage.Client(project="petrocast-hms", credentials=Credentials(request.pop("token")))
    bucket = client.bucket("petrocast-hms-" + request["bucket"])
    blob = bucket.blob(request["key"])
    if request["action"] == "put":
        blob.upload_from_filename(str(path), if_generation_match=0, checksum="crc32c")
    else:
        blob.reload()
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
            blob.download_to_file(temp, if_generation_match=blob.generation, checksum="crc32c")
            temp.flush()
            os.link(temp.name, path)
    with path.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    print(json.dumps({"node": node, "object": blob.name, "generation": blob.generation,
                      "bytes": path.stat().st_size, "sha256": sha}))


if __name__ == "__main__":
    transfer(json.load(sys.stdin))
