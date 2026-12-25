"""Stage today's Bronze from a host with access to the government portal."""
import argparse
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from data.source import COLUMNS, digest, download, prepare


def stage(project):
    day = datetime.now(timezone.utc).date()
    with TemporaryDirectory() as temp:
        for name in COLUMNS:
            uri = f"gs://{project}-bronze/{name}/fecha_extraccion={day}/source.csv"
            probe = subprocess.run(["gcloud", "storage", "objects", "describe", uri,
                                    "--format=value(generation)"], capture_output=True)
            if probe.returncode == 0:
                print("Already staged", uri)
                continue
            path = Path(temp, name + ".csv")
            url = download(name, path)
            count = prepare(name, path, path.with_suffix(".parquet"), day)
            print(name, count, flush=True)
            subprocess.run(["gcloud", "storage", "cp", "--if-generation-match=0",
                            f"--custom-metadata=source={url},sha256={digest(path)}",
                            str(path), uri], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    stage(parser.parse_args().project)
