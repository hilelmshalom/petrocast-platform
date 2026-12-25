terraform {
  backend "gcs" {}
}

variable "billing_account" {
  type      = string
  sensitive = true
}
data "google_project" "current" {}
resource "google_billing_budget" "dev" {
  billing_account = var.billing_account
  display_name    = "PetroCast monthly usage before credits"
  budget_filter {
    projects               = ["projects/${data.google_project.current.number}"]
    credit_types_treatment = "EXCLUDE_ALL_CREDITS"
    calendar_period        = "MONTH"
  }
  amount {
    specified_amount {
      currency_code = "USD"
      units         = "15"
    }
  }
  dynamic "threshold_rules" {
    for_each = [0.25, 0.5, 0.75, 0.9, 1.0]
    content {
      threshold_percent = threshold_rules.value
    }
  }
}

resource "google_project_service" "api" {
  for_each           = toset(["storage", "run", "artifactregistry", "workflows", "iam", "iamcredentials", "bigquery", "cloudbuild", "sts", "logging"])
  service            = "${each.key}.googleapis.com"
  disable_on_destroy = false
}

resource "google_service_account" "role" {
  for_each   = toset(["pipeline", "workflow", "publisher"])
  account_id = "petrocast-${each.key}"
  depends_on = [google_project_service.api]
}

resource "google_storage_bucket" "lake" {
  for_each                    = toset(["bronze", "features"])
  name                        = "${var.project}-${each.key}"
  location                    = "us-central1"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  lifecycle { prevent_destroy = true }
}
resource "google_storage_bucket_iam_member" "runtime" {
  for_each = google_storage_bucket.lake
  bucket   = each.value.name
  role     = "roles/storage.objectCreator"
  member   = "serviceAccount:${google_service_account.role["pipeline"].email}"
}
resource "google_storage_bucket_iam_member" "read" {
  bucket = google_storage_bucket.lake["bronze"].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.role["pipeline"].email}"
}
resource "google_bigquery_dataset" "layer" {
  for_each                    = toset(["raw", "silver", "audit", "gold", "geospatial", "features"])
  dataset_id                  = each.key
  location                    = "us-central1"
  default_table_expiration_ms = each.key == "raw" ? null : 2592000000
  depends_on                  = [google_project_service.api]
}
resource "google_bigquery_dataset_iam_member" "runtime" {
  for_each   = google_bigquery_dataset.layer
  dataset_id = each.value.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.role["pipeline"].email}"
}
resource "google_project_iam_member" "jobs" {
  project = var.project
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.role["pipeline"].email}"
}
resource "google_artifact_registry_repository" "images" {
  location      = "us-central1"
  repository_id = "petrocast"
  format        = "DOCKER"
  depends_on    = [google_project_service.api]
}
resource "google_artifact_registry_repository_iam_member" "push" {
  repository = google_artifact_registry_repository.images.name
  location   = "us-central1"
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.role["publisher"].email}"
}

resource "google_storage_bucket_iam_member" "feature_reader" {
  bucket = google_storage_bucket.lake["features"].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.role["pipeline"].email}"
}

resource "google_storage_bucket_iam_member" "publish" {
  bucket = google_storage_bucket.lake["features"].name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.role["pipeline"].email}"
  condition {
    title      = "MutablePointerAndExportScratch"
    expression = "resource.name == 'projects/_/buckets/${var.project}-features/objects/latest.json' || resource.name.startsWith('projects/_/buckets/${var.project}-features/objects/staging/')"
  }
}
