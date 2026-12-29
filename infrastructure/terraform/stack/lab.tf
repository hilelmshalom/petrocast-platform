variable "lab_operator" {
  description = "Google user email authorized to request short-lived lab tokens."
  type        = string
}

resource "google_service_account" "lab" {
  for_each   = toset(["ingestion", "research"])
  account_id = "petrocast-${each.key}"
  depends_on = [google_project_service.api]
}

resource "google_project_iam_custom_role" "lab_token" {
  role_id     = "petrocastLabTokenMinter"
  title       = "Mint short-lived PetroCast lab access tokens"
  permissions = ["iam.serviceAccounts.getAccessToken"]
  depends_on  = [google_project_service.api]
}

resource "google_service_account_iam_member" "lab_operator" {
  for_each           = google_service_account.lab
  service_account_id = each.value.name
  role               = google_project_iam_custom_role.lab_token.name
  member             = "user:${var.lab_operator}"
}

resource "google_storage_bucket" "research" {
  name                        = "${var.project}-research"
  location                    = "us-central1"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  lifecycle { prevent_destroy = true }
}

resource "google_storage_bucket_iam_member" "lab" {
  for_each = {
    bronze_read     = ["bronze", "ingestion", "objectViewer"]
    bronze_create   = ["bronze", "ingestion", "objectCreator"]
    features_read   = ["features", "research", "objectViewer"]
    research_read   = ["research", "research", "objectViewer"]
    research_create = ["research", "research", "objectCreator"]
  }
  bucket = each.value[0] == "research" ? google_storage_bucket.research.name : google_storage_bucket.lake[each.value[0]].name
  member = "serviceAccount:${google_service_account.lab[each.value[1]].email}"
  role   = "roles/storage.${each.value[2]}"
}
