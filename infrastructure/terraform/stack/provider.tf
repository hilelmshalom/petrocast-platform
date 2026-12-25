terraform {
  required_version = ">= 1.8"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.50"
    }
  }
}
variable "project" {
  type = string
}
provider "google" {
  user_project_override = true
  billing_project       = var.project
  project               = var.project
  region                = "us-central1"
}
