provider "google" {
  project = "example"
  region  = "europe-west1"
}

resource "google_pubsub_topic" "events" {
  name = "events"
}

resource "google_cloud_run_v2_service" "worker" {
  name     = "worker"
  location = "europe-west4"
  template {
    containers {
      image = "example/worker"
      env {
        name  = "TOPIC"
        value = "projects/example/topics/${google_pubsub_topic.events.name}"
      }
      env {
        name  = "AGAIN"
        value = google_pubsub_topic.events.id
      }
    }
  }
}

# resource "google_sql_database_instance" "old" { depends_on = [google_pubsub_topic.events] }

resource "google_storage_bucket" "note" {
  name     = "note"
  location = "EU"
  labels = {
    text = "google_cloud_run_v2_service.worker is only text here"
  }
}
