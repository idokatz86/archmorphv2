# Product icons

These icons belong to Microsoft, Amazon Web Services and Google. **They are not covered by the MIT licence of this project.** Archmorph uses them only to show their own products in architecture diagrams, next to the name of the product. Archmorph is not made, approved or sponsored by these companies.

| Owner | Source | Set |
|---|---|---|
| Microsoft | [Azure architecture icons](https://learn.microsoft.com/en-us/azure/architecture/icons/) | V25 |
| Amazon Web Services | [AWS architecture icons](https://aws.amazon.com/architecture/icons/) | 31 July 2026 |
| Google | [Google Cloud icons](https://cloud.google.com/icons) | Core products, then the older product icons, then the category |

Rules, also for agents:

- An icon stands only for the product it was made for. Never for a part of Archmorph, a generic part or a similar product.
- Do not crop, turn, recolour or change an icon. Copy the original file.
- The product name is always shown near the icon.
- A file is `CLOUD/CAPABILITY.svg`, with the names from `server/src/archmorph/catalog.json`. A test fails when one is missing.

Where a product has no icon of its own, the icon of the service it belongs to is used, such as Amazon VPC for a security group. Google publishes no icon for Managed Service for Apache Kafka, so it has the icon of its category, Data Analytics.

| File | Product | Original |
|---|---|---|
| `aws/api_gateway.svg` | Amazon API Gateway REST API | `Arch_Amazon-API-Gateway_48.svg` |
| `aws/block_storage.svg` | Amazon EBS | `Arch_Amazon-Elastic-Block-Store_48.svg` |
| `aws/cdn.svg` | Amazon CloudFront | `Arch_Amazon-CloudFront_48.svg` |
| `aws/container_registry.svg` | Amazon ECR | `Arch_Amazon-Elastic-Container-Registry_48.svg` |
| `aws/data_warehouse.svg` | Amazon Redshift | `Arch_Amazon-Redshift_48.svg` |
| `aws/dns_zone.svg` | Amazon Route 53 hosted zone | `Arch_Amazon-Route-53_48.svg` |
| `aws/encryption_key.svg` | AWS KMS key | `Arch_AWS-Key-Management-Service_48.svg` |
| `aws/event_stream.svg` | Amazon Kinesis Data Streams | `Arch_Amazon-Kinesis-Data-Streams_48.svg` |
| `aws/file_storage.svg` | Amazon EFS | `Arch_Amazon-EFS_48.svg` |
| `aws/function.svg` | AWS Lambda | `Arch_AWS-Lambda_48.svg` |
| `aws/in_memory_cache.svg` | Amazon ElastiCache | `Arch_Amazon-ElastiCache_48.svg` |
| `aws/key_value_database.svg` | Amazon DynamoDB | `Arch_Amazon-DynamoDB_48.svg` |
| `aws/load_balancer.svg` | Elastic Load Balancing | `Arch_Elastic-Load-Balancing_48.svg` |
| `aws/log_store.svg` | Amazon CloudWatch Logs log group | `Arch_Amazon-CloudWatch_48.svg` |
| `aws/managed_kubernetes.svg` | Amazon EKS | `Arch_Amazon-Elastic-Kubernetes-Service_48.svg` |
| `aws/nat_gateway.svg` | Amazon VPC NAT Gateway | `Res_Amazon-VPC_NAT-Gateway_48.svg` |
| `aws/network_firewall.svg` | Amazon VPC security group | `Arch_Amazon-Virtual-Private-Cloud_48.svg` |
| `aws/object_storage.svg` | Amazon S3 | `Arch_Amazon-Simple-Storage-Service_48.svg` |
| `aws/postgresql_database.svg` | Amazon RDS for PostgreSQL | `Arch_Amazon-RDS_48.svg` |
| `aws/publish_subscribe_topic.svg` | Amazon SNS | `Arch_Amazon-Simple-Notification-Service_48.svg` |
| `aws/queue.svg` | Amazon SQS | `Arch_Amazon-Simple-Queue-Service_48.svg` |
| `aws/secret_store.svg` | AWS Secrets Manager | `Arch_AWS-Secrets-Manager_48.svg` |
| `aws/serverless_container.svg` | Amazon ECS on AWS Fargate | `Arch_Amazon-Elastic-Container-Service_48.svg` |
| `aws/subnet.svg` | Amazon VPC subnet | `Arch_Amazon-Virtual-Private-Cloud_48.svg` |
| `aws/virtual_machine.svg` | Amazon EC2 | `Arch_Amazon-EC2_48.svg` |
| `aws/virtual_network.svg` | Amazon VPC | `Arch_Amazon-Virtual-Private-Cloud_48.svg` |
| `aws/workload_identity.svg` | AWS IAM role | `Res_AWS-Identity-Access-Management_Role_48.svg` |
| `azure/api_gateway.svg` | Azure API Management | `10042-icon-service-API-Management-Services.svg` |
| `azure/block_storage.svg` | Azure Managed Disks | `10032-icon-service-Disks.svg` |
| `azure/cdn.svg` | Azure Front Door | `10073-icon-service-Front-Door-and-CDN-Profiles.svg` |
| `azure/container_registry.svg` | Azure Container Registry | `10105-icon-service-Container-Registries.svg` |
| `azure/data_warehouse.svg` | Azure Synapse dedicated SQL pool | `00036-icon-service-SQL-Data-Warehouses.svg` |
| `azure/dns_zone.svg` | Azure DNS zone | `10064-icon-service-DNS-Zones.svg` |
| `azure/encryption_key.svg` | Azure Key Vault key | `10245-icon-service-Key-Vaults.svg` |
| `azure/event_stream.svg` | Azure Event Hubs | `00039-icon-service-Event-Hubs.svg` |
| `azure/file_storage.svg` | Azure Files | `10838-icon-service-Storage-Azure-Files.svg` |
| `azure/function.svg` | Azure Functions | `10029-icon-service-Function-Apps.svg` |
| `azure/in_memory_cache.svg` | Azure Managed Redis | `03675-icon-service-Azure-Managed-Redis.svg` |
| `azure/key_value_database.svg` | Azure Cosmos DB for NoSQL | `10121-icon-service-Azure-Cosmos-DB.svg` |
| `azure/load_balancer.svg` | Azure Load Balancer | `10062-icon-service-Load-Balancers.svg` |
| `azure/log_store.svg` | Azure Monitor Log Analytics workspace | `00009-icon-service-Log-Analytics-Workspaces.svg` |
| `azure/managed_kubernetes.svg` | Azure Kubernetes Service | `10023-icon-service-Kubernetes-Services.svg` |
| `azure/nat_gateway.svg` | Azure NAT Gateway | `10310-icon-service-NAT.svg` |
| `azure/network_firewall.svg` | Azure network security group | `10067-icon-service-Network-Security-Groups.svg` |
| `azure/object_storage.svg` | Azure Blob Storage | `10780-icon-service-Blob-Block.svg` |
| `azure/postgresql_database.svg` | Azure Database for PostgreSQL Flexible Server | `10131-icon-service-Azure-Database-PostgreSQL-Server.svg` |
| `azure/publish_subscribe_topic.svg` | Azure Service Bus topics | `10836-icon-service-Azure-Service-Bus.svg` |
| `azure/queue.svg` | Azure Service Bus queues | `10836-icon-service-Azure-Service-Bus.svg` |
| `azure/secret_store.svg` | Azure Key Vault | `10245-icon-service-Key-Vaults.svg` |
| `azure/serverless_container.svg` | Azure Container Apps | `02884-icon-service-Worker-Container-App.svg` |
| `azure/subnet.svg` | Azure virtual network subnet | `02742-icon-service-Subnet.svg` |
| `azure/virtual_machine.svg` | Azure Virtual Machines | `10021-icon-service-Virtual-Machine.svg` |
| `azure/virtual_network.svg` | Azure Virtual Network | `10061-icon-service-Virtual-Networks.svg` |
| `azure/workload_identity.svg` | Azure user-assigned managed identity | `10227-icon-service-Managed-Identities.svg` |
| `gcp/api_gateway.svg` | API Gateway | `cloud_api_gateway.svg` |
| `gcp/block_storage.svg` | Google Cloud Hyperdisk | `Hyperdisk-512-color.svg` |
| `gcp/cdn.svg` | Cloud CDN | `cloud_cdn.svg` |
| `gcp/container_registry.svg` | Artifact Registry | `artifact_registry.svg` |
| `gcp/data_warehouse.svg` | BigQuery | `BigQuery-512-color.svg` |
| `gcp/dns_zone.svg` | Cloud DNS managed zone | `cloud_dns.svg` |
| `gcp/encryption_key.svg` | Cloud KMS key | `key_management_service.svg` |
| `gcp/event_stream.svg` | Managed Service for Apache Kafka | `DataAnalytics-512-color.svg` |
| `gcp/file_storage.svg` | Filestore | `filestore.svg` |
| `gcp/function.svg` | Cloud Run functions | `cloud_functions.svg` |
| `gcp/in_memory_cache.svg` | Memorystore for Redis | `memorystore.svg` |
| `gcp/key_value_database.svg` | Firestore | `firestore.svg` |
| `gcp/load_balancer.svg` | Cloud Load Balancing | `cloud_load_balancing.svg` |
| `gcp/log_store.svg` | Cloud Logging bucket | `cloud_logging.svg` |
| `gcp/managed_kubernetes.svg` | Google Kubernetes Engine | `GKE-512-color.svg` |
| `gcp/nat_gateway.svg` | Cloud NAT | `cloud_nat.svg` |
| `gcp/network_firewall.svg` | VPC firewall | `cloud_firewall_rules.svg` |
| `gcp/object_storage.svg` | Cloud Storage | `Cloud_Storage-512-color.svg` |
| `gcp/postgresql_database.svg` | Cloud SQL for PostgreSQL | `CloudSQL-512-color.svg` |
| `gcp/publish_subscribe_topic.svg` | Pub/Sub | `pubsub.svg` |
| `gcp/queue.svg` | Cloud Tasks | `cloud_tasks.svg` |
| `gcp/secret_store.svg` | Secret Manager | `secret_manager.svg` |
| `gcp/serverless_container.svg` | Cloud Run | `CloudRun-512-color-rgb.svg` |
| `gcp/subnet.svg` | VPC subnetwork | `virtual_private_cloud.svg` |
| `gcp/virtual_machine.svg` | Compute Engine | `ComputeEngine-512-color-rgb.svg` |
| `gcp/virtual_network.svg` | Virtual Private Cloud | `virtual_private_cloud.svg` |
| `gcp/workload_identity.svg` | Google service account | `identity_and_access_management.svg` |
