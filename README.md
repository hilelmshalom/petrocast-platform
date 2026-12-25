# PetroCast Platform

A Google Cloud data platform for forecasting oil production in Argentina.
The first release prepares monthly unconventional production for [PetroCast Research](https://github.com/hilelmshalom/petrocast-research).

[Data contract](contracts/README.md) · [Project credits](ACKNOWLEDGEMENTS.md)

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

1. A manual Workflow runs one Cloud Run Job. The job downloads both CSV files and stores the original bytes in a private Bronze bucket. The first file for each UTC day wins. Reruns reuse its object generation and verify the digest.
2. A streaming parser strips embedded carriage returns in the parsing copy, rejects schema drift in required fields and writes Parquet. BigQuery load jobs atomically replace one Raw date partition per source.
3. dbt creates isolated tables with a date and run suffix. Silver normalizes types and units. Audit checks key uniqueness, completeness, physical ranges and reference coverage. Duplicate keys block publication instead of silently picking a winner. Gold models represent wells, areas, companies, months and monthly production. Geospatial uses valid Argentina coordinates. Features keeps short histories and months with zero operating days.
4. A failed build leaves the last published snapshot intact. Only a complete export advances the generation-guarded pointer. Concurrent attempts to update the same generation cannot both succeed. A failed run can leave intermediate partitions or unpublished files. Use the manifest for consumption.
5. Review the run-specific audit.quality_results and audit.quality_flags tables before training. Inventory mismatches, negative volumes, invalid operating days and coordinates are warnings. Some coordinates and depths fall back to the inventory at extraction time.

## Operations

See the [Terraform runbook](infrastructure/README.md). CI tests the offline graph with synthetic inputs and validates Terraform. Main publishes a commit-tagged image via GitHub OIDC. Deployment and refresh are manual.

```bash
gcloud workflows run refresh-medallion --location=us-central1 --project=petrocast-hms
gcloud storage cat gs://petrocast-hms-features/latest.json
```

Read the referenced manifest once and fetch only its listed files with a read-only identity.
Buckets remain private even though the code is public. Never commit data, Terraform state or credentials.

The job prints elapsed seconds, source rows, billed query bytes reported by dbt and the final count query,
and a USD estimate at $6.25/TiB before allowances. This excludes compute, storage, networking,
metadata operations and any jobs without adapter statistics. Check Cloud Billing for actual charges.
The initial release ends at dataset publication. Training, the forecast API and the website are separate milestones.

### Portal connectivity

The public energy catalog can time out from a cloud region. Before a refresh, an operator
with object creation and read access can stage today's files from a connected workstation.
The helper downloads from the same catalog, validates CSV structure and row counts,
and uses create-only uploads. Repeated staging on the same UTC day skips existing files.

```bash
python -m data.stage --project petrocast-hms
gcloud workflows run refresh-medallion --location=us-central1 --project=petrocast-hms
```

The job verifies each staged SHA-256 and reuses the immutable object. A new extraction
date needs fresh files. The local helper requires gcloud on PATH.
