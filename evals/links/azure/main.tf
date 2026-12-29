resource "azurerm_virtual_network" "main" {
  location      = "West Europe"
  address_space = ["10.0.0.0/16"]
}

resource "azurerm_subnet" "app" {
  virtual_network_name = azurerm_virtual_network.main.name
}

resource "azurerm_lb" "front" {
  location = "West Europe"
  sku      = "Standard"
}

resource "azurerm_lb_backend_address_pool" "shop" {
  loadbalancer_id = azurerm_lb.front.id
}

resource "azurerm_lb_rule" "https" {
  loadbalancer_id          = azurerm_lb.front.id
  backend_address_pool_ids = [azurerm_lb_backend_address_pool.shop.id]
  protocol                 = "Tcp"
}

resource "azurerm_network_interface" "shop" {
  location = "West Europe"

  ip_configuration {
    name      = "main"
    subnet_id = azurerm_subnet.app.id
  }
}

resource "azurerm_network_interface_backend_address_pool_association" "shop" {
  network_interface_id    = azurerm_network_interface.shop.id
  backend_address_pool_id = azurerm_lb_backend_address_pool.shop.id
}

resource "azurerm_linux_virtual_machine" "shop" {
  location              = "West Europe"
  network_interface_ids = [azurerm_network_interface.shop.id]
}
