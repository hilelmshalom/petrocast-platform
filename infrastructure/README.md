# Deployment

Use Terraform 1.12.2 and gcloud. Commands below assume Bash in the repository root.
Select a dedicated billed project and an identity allowed to administer project resources and create budgets.
Never save a service account key in either repository.

```bash
export TF_VAR_project=petrocast-hms
export TF_VAR_lab_operator=$(gcloud config get-value account)
export TF_VAR_billing_account=$(gcloud billing projects describe "$TF_VAR_project" --format='value(billingAccountName)' | cut -d/ -f2)
gcloud auth application-default login
gcloud services enable serviceusage.googleapis.com cloudbilling.googleapis.com billingbudgets.googleapis.com storage.googleapis.com cloudresourcemanager.googleapis.com --project="$TF_VAR_project"
gcloud beta services identity create --service=workflows.googleapis.com --project="$TF_VAR_project"
export bucket="$TF_VAR_project-tfstate"
cd infrastructure/terraform
```

Keep `TF_VAR_lab_operator` set to the designated operator's email across deployments.
Changing it transfers token issuance authority for both lab accounts.

For an existing installation, initialize both backends below. Only for a brand new project,
first run the bootstrap with a local backend by temporarily moving bootstrap/remote.tf out
of that directory. Run terraform init, plan and apply inside bootstrap, restore remote.tf,
then add -migrate-state to the first init below.

```bash
terraform -chdir=bootstrap init -backend-config="bucket=$bucket" -backend-config=prefix=bootstrap
terraform -chdir=stack init -backend-config="bucket=$bucket" -backend-config=prefix=dev
```

For the first stack apply only, set TF_VAR_image to an empty string to provision data resources
and the registry before building an image. On an existing deployment that would remove the job and workflow.
The federated publisher trusts the numeric repository and owner IDs and main push events.
Change both IDs and the workflow configuration if deploying a fork.
For normal updates choose a reviewed commit that passed CI and was published.

```bash
export TF_VAR_image="us-central1-docker.pkg.dev/$TF_VAR_project/petrocast/medallion:$(git rev-parse HEAD)"
gcloud artifacts docker images describe "$TF_VAR_image" --project="$TF_VAR_project"
terraform -chdir=stack plan -out=release.tfplan
terraform -chdir=stack apply release.tfplan
```

Rollback by deploying the prior image reference. A model consumer can independently pin
a previous immutable snapshot manifest. The bootstrap bucket has versioning and public
access prevention. Keep state restricted. The runtime can append Bronze objects and
create immutable exports, update latest.json and clean export scratch. The workflow can invoke the data job with overrides and read execution status in the project. CI publishes
images without deployment privileges.

The project budget tracks usage before credits. Thresholds are 25, 50, 75, 90 and 100 percent
of USD 15 per month. Notifications go to the billing account's default recipients. This is
not a hard cap. No schedule is enabled. Derived BigQuery tables expire after 30 days.
Legacy Raw partitions, Bronze originals, exported Parquet and images persist and incur storage costs.
Review them before retiring the project. Do not delete shared billing accounts.


### Source history rollout

Verify the active project and both remote backends. Review the plan for job, Workflow and IAM updates. Deploy with refreshes paused and a pinned image digest. No bucket or dataset replacement is expected. The new build creates expiring Raw tables with per-run suffixes. The original partitioned tables remain available. Only the staging prefix and latest.json allow runtime overwrites or deletes.

Smoke-test a staged observation twice. Verify a first publication followed by unchanged status and an unchanged pointer generation. Verify the pinned source generations and shard checksums. To roll back, restore the previous job, Workflow and IAM definitions together and retain all published objects. Older staging commands require the previous CLI.

## Supervised direct transfers

Run from the Platform root on WSL with the university VPN connected and the designated
operator signed into gcloud. Node 06 uses SSH alias `lab-s004-2` and 14 uses `lab-s004`.
Each invocation sends a 10-minute service account access token over SSH stdin. The
node transfers bytes directly with Cloud Storage. Local paths are relative to
`~/scratch/petrocast` on that node. Both directions require a new destination.

```bash
python -m data.lab_storage 06 get features latest.json downloads/check-01/latest.json
python -m data.lab_storage 14 put research experiments/run-01/metrics.json experiments/run-01/metrics.json
```

Resolve the manifest from one downloaded pointer, pin the listed files and validate
them with Research. Research can read Features and read/create Research objects.
Ingestion can read/create Bronze objects. A single object transfer does not publish
a complete observation. Use the [weekly capture](../README.md#weekly-lab-ingestion)
for paired source validation, receipts and observation IDs. No service account keys
or recurring jobs are required.
