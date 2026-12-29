resource "google_compute_global_forwarding_rule" "https" {
  target     = google_compute_target_https_proxy.shop.id
  port_range = "443"
}

resource "google_compute_target_https_proxy" "shop" {
  url_map = google_compute_url_map.shop.id
}

resource "google_compute_url_map" "shop" {
  default_service = google_compute_backend_service.shop.id
}

resource "google_compute_backend_service" "shop" {
  backend {
    group = google_compute_region_network_endpoint_group.shop.id
  }
}

resource "google_compute_region_network_endpoint_group" "shop" {
  region                = "europe-west4"
  network_endpoint_type = "SERVERLESS"

  cloud_run {
    service = google_cloud_run_v2_service.shop.name
  }
}

resource "google_cloud_run_v2_service" "shop" {
  location = "europe-west4"

  template {
    containers {
      image = "example/shop"
      env {
        name  = "DATABASE"
        value = google_sql_database_instance.orders.connection_name
      }
    }
  }
}

resource "google_sql_database_instance" "orders" {
  region           = "europe-west4"
  database_version = "POSTGRES_17"
}
