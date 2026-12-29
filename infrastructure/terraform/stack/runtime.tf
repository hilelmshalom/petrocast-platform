variable "image" {
  type        = string
  description = "Explicit image tag or digest. Pass an empty string only for initial infrastructure setup."
}
resource "google_cloud_run_v2_job" "medallion" {
  count               = var.image == "" ? 0 : 1
  name                = "medallion"
  location            = "us-central1"
  deletion_protection = false
  template {
    template {
      service_account = google_service_account.role["pipeline"].email
      timeout         = "1800s"
      max_retries     = 0
      containers {
        image = var.image
        env {
          name  = "PIPELINE_IMAGE"
          value = var.image
        }
        args = ["--project", var.project]
        resources {
          limits = {
            cpu    = "2"
            memory = "4Gi"
          }
        }
      }
    }
  }
  depends_on = [google_project_service.api]
}
resource "google_cloud_run_v2_job_iam_member" "invoke" {
  count    = var.image == "" ? 0 : 1
  name     = google_cloud_run_v2_job.medallion[0].name
  location = "us-central1"
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${google_service_account.role["workflow"].email}"
}
resource "google_workflows_workflow" "refresh" {
  count               = var.image == "" ? 0 : 1
  name                = "refresh-medallion"
  region              = "us-central1"
  deletion_protection = false
  service_account     = google_service_account.role["workflow"].id
  source_contents     = <<-YAML
    main:
      params: [input]
      steps:
        - initialize:
            assign:
              - observation_id: ""
        - read_input:
            switch:
              - condition: $${input != null}
                assign:
                  - observation_id: $${default(map.get(input, "observation_id"), "")}
        - refresh:
            call: googleapis.run.v1.namespaces.jobs.run
            args:
              name: namespaces/${var.project}/jobs/${google_cloud_run_v2_job.medallion[0].name}
              location: us-central1
              body:
                overrides:
                  containerOverrides:
                    - env:
                        - name: OBSERVATION_ID
                          value: $${observation_id}
              connector_params:
                timeout: 2100
            result: execution
        - published:
            return:
              execution: $${execution.metadata.name}
              pointer: gs://${google_storage_bucket.lake["features"].name}/latest.json
  YAML
  depends_on          = [google_cloud_run_v2_job_iam_member.invoke, google_project_iam_member.poll]
}

# The Workflows connector polls the execution after invoking the job.
resource "google_project_iam_custom_role" "poll" {
  role_id     = "petrocastExecutionPoller"
  title       = "Read job execution status"
  permissions = ["run.executions.get"]
  depends_on  = [google_project_service.api]
}
resource "google_project_iam_member" "poll" {
  project = var.project
  role    = google_project_iam_custom_role.poll.name
  member  = "serviceAccount:${google_service_account.role["workflow"].email}"
}
