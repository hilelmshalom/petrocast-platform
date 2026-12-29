# PetroCast Platform

A Google Cloud data platform for forecasting oil production in Argentina.
The first release prepares monthly unconventional production for [PetroCast Research](https://github.com/hilelmshalom/petrocast-research).

[Roadmap and ADRs](docs/roadmap.md) · [Data contract](contracts/README.md) · [Project credits](ACKNOWLEDGEMENTS.md)

## Run offline

Use Python 3.12 in a virtual environment from the repository root.

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m data.pipeline
```

The last command resolves the two public resources using the [national energy catalog](https://datos.energia.gob.ar/api/3/action/package_show?id=e348442a-ba5d-4b02-a0fe-c37d72e7af1a).
To reuse downloads, pass `--source-dir work` or a directory containing
`listado_pozos.csv` and `produccion_no_convencional.csv`. Run one local build at a time per checkout.
DuckDB runs the same dbt graph as BigQuery, using WKT points in place of GEOGRAPHY.
Read `work/latest.json` to locate the validated manifest. The local database is scratch space.
The research example accepts the directory containing the manifest and Parquet files.

## Data flow

1. A manual Workflow runs one Cloud Run Job. Direct downloads and workstation staging use the same capture path. Private Bronze stores every distinct file by SHA-256. Each observation pins both generations. A failed capture can leave individual receipts without a complete observation.
2. The parser normalizes embedded carriage returns in its parsing copy and validates required fields. Builds with unchanged inputs, code, contract and dependencies reuse the last publication. Each changed build loads separate Raw tables expiring after 30 days. Legacy partitions remain intact.
3. dbt creates isolated tables with a date and run suffix. Silver normalizes types and units. Audit checks key uniqueness, completeness, physical ranges and reference coverage. Duplicate keys block publication instead of silently picking a winner. Gold models represent wells, areas, companies, months and monthly production. Geospatial uses valid Argentina coordinates. Features keeps short histories and months with zero operating days.
4. A failed build leaves the last published snapshot intact. Only a complete export advances the generation-guarded pointer. Concurrent attempts to update the same generation cannot both succeed. A failed run can leave intermediate partitions or unpublished files. Use the manifest for consumption.
5. Review the run-specific audit.quality_results and audit.quality_flags tables before training. Inventory mismatches, negative volumes, invalid operating days and coordinates are warnings. Some coordinates and depths fall back to the inventory at extraction time.

## Operations

See the [Terraform runbook](infrastructure/README.md). CI tests the offline graph with synthetic inputs and validates Terraform. Main publishes a commit-tagged image via GitHub OIDC. Deployment and refresh are manual.

```bash
gcloud workflows run refresh-medallion --location=us-central1 --project=petrocast-hms
gcloud storage cat gs://petrocast-hms-features/latest.json --project=petrocast-hms
```

Read the referenced manifest once and fetch only its listed files with a read-only identity.
Buckets remain private even though the code is public. Never commit data, Terraform state or credentials.

The job prints elapsed seconds, source rows, billed query bytes reported by dbt and the final count query,
and a USD estimate at $6.25/TiB before allowances. This excludes compute, storage, networking,
metadata operations and any jobs without adapter statistics. Check Cloud Billing for actual charges.
The initial release ends at dataset publication. Training, the forecast API and the website are separate milestones.

### Weekly lab ingestion

An operator starts the capture **Saturdays at 10:00 Argentina time** (`America/Argentina/Buenos_Aires`, 13:00 UTC). The [monthly source](docs/decisions/001-history.md#weekly-capture--2026-12-26) can revise past months. Download both CSVs once per session, even when the catalog looks unchanged.

Use the lab for authorized academic work. From the repository root in WSL, connect to the university VPN, keep one SSH slot free and stay present until the command exits. The tested alias `lab-s004-2` must reach `labo-s004-06` with the [pinned ingestion image](data/lab.py) already loaded. Docker uses one CPU, 2 GiB of memory and a private temporary directory under the node's local `~/scratch`. The workstation checks the transferred hashes, validates the CSVs and handles all cloud access.

Choose one command per session. For a rehearsal with temporary files only, run

```bash
.venv/bin/python -m data.stage --lab --dry-run
```

For the weekly Bronze capture, check the active WSL `gcloud` account. The lab mode uses its short-lived access token in WSL memory. It needs read and create access to `petrocast-hms-bronze`. Keep all Google credentials off the shared nodes.

```bash
gcloud auth list --filter=status:ACTIVE
.venv/bin/python -m data.stage --lab --project petrocast-hms
```

Save the printed observation ID. Verify the two sources, row counts, SHA-256 hashes and pinned generations in the receipt. Replace the placeholder with that ID.

```bash
observation='<observation_id>'
gcloud storage cat "gs://petrocast-hms-bronze/observations/$observation.json"
```

If the transfer fails, inspect the error and check the lab session before retrying manually. If the final response was lost, check Bronze for a complete receipt first. A missed Saturday can be recovered in the next supervised window using the actual capture time. Keep the receipt for a separate manual build once the [observation-aware job and Workflow](infrastructure/README.md) are deployed.

```bash
gcloud workflows run refresh-medallion --location=us-central1 --project=petrocast-hms \
  --data="{\"observation_id\":\"$observation\"}"
```

### Independent annual Capítulo IV pilot

Start the 2026 pilot from the workstation. It selects the reviewed annual CSV by
resource ID, checks the filing variant, validates the CSV schema and year, and prints a
JSON receipt. The weekly pair keeps its own pinned image and Workflow.

For a supervised lab rehearsal, use the same VPN, SSH alias, node and resource limits
as the [weekly capture](#weekly-lab-ingestion). Keep the session open until validation
finishes. The annual image resolves the catalog and streams one CSV over SSH. WSL
checks the transfer digest, resource identity, reported size and CSV contents.

```bash
.venv/bin/python -m data.annual --lab --dry-run
```

This rehearsal uses temporary files only. Its printed ID cannot be replayed. To retain
a capture, replace `--dry-run` with `--local work/bronze` or `--project petrocast-hms`.
In lab mode only WSL obtains a short-lived gcloud token for a cloud capture. Omit
`--lab` for replay, which always runs on the workstation.

The annual image is loaded on node 06 as `petrocast-ingestion:annual-1c0367c02983`.
The SSH command uses the [immutable image ID](data/lab.py) with pulling disabled.
To refresh it, build `Dockerfile.ingestion` for Linux amd64 with `--provenance=false`,
transfer the tagged image with `docker save` and `docker load` over SSH, and verify the
same image ID on both hosts before updating `ANNUAL_IMAGE`. Keep `WEEKLY_IMAGE`
unchanged. The image defaults to `data.stage`. Use `--entrypoint python` with
`-m data.annual --dry-run` to exercise the annual CLI directly in Docker.

For a direct workstation download, choose one capture mode. The first uses temporary storage. The second keeps a local
Bronze archive. Both download the same [official annual resource](https://datos.energia.gob.ar/dataset/produccion-de-petroleo-y-gas-por-pozo).

```bash
.venv/bin/python -m data.annual --dry-run
.venv/bin/python -m data.annual --local work/bronze
```

For a direct cloud capture, use `--project petrocast-hms` in place of `--local work/bronze`
with workstation Application Default Credentials and Bronze read/create access.
The command archives original bytes by SHA-256 and records a receipt before validation.
Only successful captures create `annual/observations/<observation_id>.json`.
Failures are recorded under `annual/failures/`.

To verify an archived capture, repeat its local or cloud command with
`--replay <observation_id>`. Replay checks the archived bytes and row count without
contacting the catalog. Cloud replay pins the object generation. Annual IDs are only
for this pilot. Silver transformations and cross-source reconciliation are separate steps.

### Direct workstation fallback

Use workstation staging when the portal times out from Cloud Run. The helper uses Application Default Credentials with read and create access to Bronze. Deploy the new job and Workflow together before using this interface. Check the active project before making requests.

```bash
gcloud config get-value project
observation=$(python -m data.stage --project petrocast-hms) &&
gcloud workflows run refresh-medallion --location=us-central1 --project=petrocast-hms \
  --data="{\"observation_id\":\"$observation\"}"
```

Reuse the ID to retry a failed build. Omitting it requests a fresh download. Inspect `runs/<run>/result.json` in Features for publication, unchanged inputs or failure. A started run without a result needs reconciliation against the current pointer and its previous runs. Never select a snapshot by listing export directories.
