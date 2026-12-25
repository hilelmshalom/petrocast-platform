"""Capture a complete Bronze observation from a connected workstation."""

import argparse
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from google.cloud import storage

from data.history import capture, now, record


def stage(project):
    bucket = storage.Client(project=project).bucket(project + "-bronze")
    day = datetime.now(UTC).date()
    observation = day.strftime("%Y%m%d") + "_" + uuid4().hex[:12]
    try:
        with TemporaryDirectory() as temp:
            capture(Path(temp), bucket, None, observation, day)
    except Exception as exc:
        record(None, bucket, f"failures/{observation}.json", {"at": now(), "error": type(exc).__name__})
        raise
    print(observation)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    stage(parser.parse_args().project)
