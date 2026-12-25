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

### Portal connectivity

Use workstation staging when the portal times out from Cloud Run. The helper uses Application Default Credentials with read and create access to Bronze. Deploy the new job and Workflow together before using this interface. Check the active project before making requests.

```bash
gcloud config get-value project
observation=$(python -m data.stage --project petrocast-hms) &&
gcloud workflows run refresh-medallion --location=us-central1 --project=petrocast-hms \
  --data="{\"observation_id\":\"$observation\"}"
```

Reuse the ID to retry a failed build. Omitting it requests a fresh download. Inspect `runs/<run>/result.json` in Features for publication, unchanged inputs or failure. A started run without a result needs reconciliation against the current pointer and its previous runs. Never select a snapshot by listing export directories.
