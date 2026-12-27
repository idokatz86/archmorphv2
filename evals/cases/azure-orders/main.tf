resource "azurerm_resource_group" "app" {
  name     = "orders"
  location = "swedencentral"
}

resource "azurerm_servicebus_namespace" "bus" {
  name                = "orders-bus"
  location            = azurerm_resource_group.app.location
  resource_group_name = azurerm_resource_group.app.name
  sku                 = "Standard"
}

resource "azurerm_servicebus_queue" "incoming" {
  name         = "incoming"
  namespace_id = azurerm_servicebus_namespace.bus.id
}

resource "azurerm_postgresql_flexible_server" "orders" {
  name                = "orders-db"
  location            = "swedencentral"
  resource_group_name = azurerm_resource_group.app.name
  zone                = "1"
}

resource "azurerm_container_app" "api" {
  name                = "orders-api"
  resource_group_name = azurerm_resource_group.app.name
  template {
    container {
      name  = "api"
      image = var.image
      env {
        name  = "DB_HOST"
        value = azurerm_postgresql_flexible_server.orders.fqdn
      }
      env {
        name  = "QUEUE"
        value = azurerm_servicebus_queue.incoming.name
      }
    }
  }
}
