resource "google_storage_bucket" "state" {
  name                        = "${var.project}-tfstate"
  location                    = "us-central1"
  public_access_prevention    = "enforced"
  uniform_bucket_level_access = true
  versioning { enabled = true }
  lifecycle { prevent_destroy = true }
}
