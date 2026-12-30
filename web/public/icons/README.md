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
- A file is `CLOUD/NAME.svg`. The name is a capability or a product's `icon` in `server/src/archmorph/catalog.json`. A test fails when one is missing.

Where a product has no icon of its own, the icon of the service it belongs to is used, such as Amazon VPC for a security group. Google publishes no icon for Managed Service for Apache Kafka, so it has the icon of its category, Data Analytics.

| File | Product | Original |
|---|---|---|
| `aws/agentcore.svg` | Amazon Bedrock AgentCore Runtime | `Arch_Amazon-Bedrock-AgentCore_48.svg` |
| `aws/api_gateway.svg` | Amazon API Gateway REST API | `Arch_Amazon-API-Gateway_48.svg` |
| `aws/app_runner.svg` | AWS App Runner | `Arch_AWS-App-Runner_48.svg` |
| `aws/appsync.svg` | AWS AppSync | `Arch_AWS-AppSync_48.svg` |
| `aws/athena.svg` | Amazon Athena | `Arch_Amazon-Athena_48.svg` |
| `aws/aws_network_firewall.svg` | AWS Network Firewall | `Arch_AWS-Network-Firewall_48.svg` |
| `aws/backup.svg` | AWS Backup | `Arch_AWS-Backup_48.svg` |
| `aws/batch.svg` | AWS Batch | `Arch_AWS-Batch_48.svg` |
| `aws/bedrock.svg` | Amazon Bedrock | `Arch_Amazon-Bedrock_48.svg` |
| `aws/block_storage.svg` | Amazon EBS | `Arch_Amazon-Elastic-Block-Store_48.svg` |
| `aws/cdn.svg` | Amazon CloudFront | `Arch_Amazon-CloudFront_48.svg` |
| `aws/certificate_manager.svg` | AWS Certificate Manager | `Arch_AWS-Certificate-Manager_48.svg` |
| `aws/cloudformation.svg` | AWS CloudFormation | `Arch_AWS-CloudFormation_48.svg` |
| `aws/cloudtrail.svg` | AWS CloudTrail | `Arch_AWS-CloudTrail_48.svg` |
| `aws/codebuild.svg` | AWS CodeBuild | `Arch_AWS-CodeBuild_48.svg` |
| `aws/codepipeline.svg` | AWS CodePipeline | `Arch_AWS-CodePipeline_48.svg` |
| `aws/cognito.svg` | Amazon Cognito | `Arch_Amazon-Cognito_48.svg` |
| `aws/container_registry.svg` | Amazon ECR | `Arch_Amazon-Elastic-Container-Registry_48.svg` |
| `aws/data_firehose.svg` | Amazon Data Firehose | `Arch_Amazon-Data-Firehose_48.svg` |
| `aws/data_warehouse.svg` | Amazon Redshift | `Arch_Amazon-Redshift_48.svg` |
| `aws/direct_connect.svg` | AWS Direct Connect | `Arch_AWS-Direct-Connect_48.svg` |
| `aws/dns_zone.svg` | Amazon Route 53 hosted zone | `Arch_Amazon-Route-53_48.svg` |
| `aws/documentdb.svg` | Amazon DocumentDB | `Arch_Amazon-DocumentDB_48.svg` |
| `aws/ec2_auto_scaling.svg` | Amazon EC2 Auto Scaling | `Arch_Amazon-EC2-Auto-Scaling_48.svg` |
| `aws/elastic_beanstalk.svg` | AWS Elastic Beanstalk | `Arch_AWS-Elastic-Beanstalk_48.svg` |
| `aws/emr.svg` | Amazon EMR | `Arch_Amazon-EMR_48.svg` |
| `aws/encryption_key.svg` | AWS KMS key | `Arch_AWS-Key-Management-Service_48.svg` |
| `aws/event_stream.svg` | Amazon Kinesis Data Streams | `Arch_Amazon-Kinesis-Data-Streams_48.svg` |
| `aws/eventbridge.svg` | Amazon EventBridge | `Arch_Amazon-EventBridge_48.svg` |
| `aws/file_storage.svg` | Amazon EFS | `Arch_Amazon-EFS_48.svg` |
| `aws/fsx.svg` | Amazon FSx | `Arch_Amazon-FSx_48.svg` |
| `aws/function.svg` | AWS Lambda | `Arch_AWS-Lambda_48.svg` |
| `aws/global_accelerator.svg` | AWS Global Accelerator | `Arch_AWS-Global-Accelerator_48.svg` |
| `aws/glue.svg` | AWS Glue | `Arch_AWS-Glue_48.svg` |
| `aws/guardduty.svg` | Amazon GuardDuty | `Arch_Amazon-GuardDuty_48.svg` |
| `aws/iam.svg` | AWS IAM | `Arch_AWS-Identity-and-Access-Management_48.svg` |
| `aws/in_memory_cache.svg` | Amazon ElastiCache | `Arch_Amazon-ElastiCache_48.svg` |
| `aws/internet_gateway.svg` | Amazon VPC internet gateway | `Res_Amazon-VPC_Internet-Gateway_48.svg` |
| `aws/key_value_database.svg` | Amazon DynamoDB | `Arch_Amazon-DynamoDB_48.svg` |
| `aws/load_balancer.svg` | Elastic Load Balancing | `Arch_Elastic-Load-Balancing_48.svg` |
| `aws/log_store.svg` | Amazon CloudWatch Logs log group | `Arch_Amazon-CloudWatch_48.svg` |
| `aws/managed_kubernetes.svg` | Amazon EKS | `Arch_Amazon-Elastic-Kubernetes-Service_48.svg` |
| `aws/mq.svg` | Amazon MQ | `Arch_Amazon-MQ_48.svg` |
| `aws/msk.svg` | Amazon MSK | `Arch_Amazon-Managed-Streaming-for-Apache-Kafka_48.svg` |
| `aws/nat_gateway.svg` | Amazon VPC NAT Gateway | `Res_Amazon-VPC_NAT-Gateway_48.svg` |
| `aws/neptune.svg` | Amazon Neptune | `Arch_Amazon-Neptune_48.svg` |
| `aws/network_firewall.svg` | Amazon VPC security group | `Arch_Amazon-Virtual-Private-Cloud_48.svg` |
| `aws/object_storage.svg` | Amazon S3 | `Arch_Amazon-Simple-Storage-Service_48.svg` |
| `aws/opensearch.svg` | Amazon OpenSearch Service | `Arch_Amazon-OpenSearch-Service_48.svg` |
| `aws/postgresql_database.svg` | Amazon RDS for PostgreSQL | `Arch_Amazon-RDS_48.svg` |
| `aws/publish_subscribe_topic.svg` | Amazon SNS | `Arch_Amazon-Simple-Notification-Service_48.svg` |
| `aws/queue.svg` | Amazon SQS | `Arch_Amazon-Simple-Queue-Service_48.svg` |
| `aws/sagemaker_ai.svg` | Amazon SageMaker AI | `Arch_Amazon-SageMaker-AI_48.svg` |
| `aws/secret_store.svg` | AWS Secrets Manager | `Arch_AWS-Secrets-Manager_48.svg` |
| `aws/serverless_container.svg` | Amazon ECS on AWS Fargate | `Arch_Amazon-Elastic-Container-Service_48.svg` |
| `aws/ses.svg` | Amazon SES | `Arch_Amazon-Simple-Email-Service_48.svg` |
| `aws/site_to_site_vpn.svg` | AWS Site-to-Site VPN | `Arch_AWS-Site-to-Site-VPN_48.svg` |
| `aws/step_functions.svg` | AWS Step Functions | `Arch_AWS-Step-Functions_48.svg` |
| `aws/subnet.svg` | Amazon VPC subnet | `Arch_Amazon-Virtual-Private-Cloud_48.svg` |
| `aws/systems_manager.svg` | AWS Systems Manager parameter | `Arch_AWS-Systems-Manager_48.svg` |
| `aws/transit_gateway.svg` | AWS Transit Gateway | `Arch_AWS-Transit-Gateway_48.svg` |
| `aws/virtual_machine.svg` | Amazon EC2 | `Arch_Amazon-EC2_48.svg` |
| `aws/virtual_network.svg` | Amazon VPC | `Arch_Amazon-Virtual-Private-Cloud_48.svg` |
| `aws/vpc_endpoint.svg` | Amazon VPC endpoint | `Res_Amazon-VPC_Endpoints_48.svg` |
| `aws/waf.svg` | AWS WAF | `Arch_AWS-WAF_48.svg` |
| `aws/workload_identity.svg` | AWS IAM role | `Res_AWS-Identity-Access-Management_Role_48.svg` |
| `azure/ai_search.svg` | Azure AI Search | `10044-icon-service-Cognitive-Search.svg` |
| `azure/api_gateway.svg` | Azure API Management | `10042-icon-service-API-Management-Services.svg` |
| `azure/app_configuration.svg` | Azure App Configuration | `10219-icon-service-App-Configuration.svg` |
| `azure/app_service.svg` | Azure App Service | `10035-icon-service-App-Services.svg` |
| `azure/app_service_plan.svg` | Azure App Service plan | `00046-icon-service-App-Service-Plans.svg` |
| `azure/application_gateway.svg` | Azure Application Gateway | `10076-icon-service-Application-Gateways.svg` |
| `azure/application_insights.svg` | Azure Monitor Application Insights | `00012-icon-service-Application-Insights.svg` |
| `azure/bastion.svg` | Azure Bastion | `02422-icon-service-Bastions.svg` |
| `azure/block_storage.svg` | Azure Managed Disks | `10032-icon-service-Disks.svg` |
| `azure/cache_for_redis.svg` | Azure Cache for Redis | `10137-icon-service-Cache-Redis.svg` |
| `azure/cdn.svg` | Azure Front Door | `10073-icon-service-Front-Door-and-CDN-Profiles.svg` |
| `azure/container_apps_environment.svg` | Azure Container Apps environment | `02989-icon-service-Container-Apps-Environments.svg` |
| `azure/container_instances.svg` | Azure Container Instances | `10104-icon-service-Container-Instances.svg` |
| `azure/container_registry.svg` | Azure Container Registry | `10105-icon-service-Container-Registries.svg` |
| `azure/data_factory.svg` | Azure Data Factory | `10126-icon-service-Data-Factories.svg` |
| `azure/data_warehouse.svg` | Azure Synapse dedicated SQL pool | `00036-icon-service-SQL-Data-Warehouses.svg` |
| `azure/databricks.svg` | Azure Databricks | `10787-icon-service-Azure-Databricks.svg` |
| `azure/dns_private_resolver.svg` | Azure DNS Private Resolver | `02882-icon-service-DNS-Private-Resolver.svg` |
| `azure/dns_zone.svg` | Azure DNS zone | `10064-icon-service-DNS-Zones.svg` |
| `azure/encryption_key.svg` | Azure Key Vault key | `10245-icon-service-Key-Vaults.svg` |
| `azure/event_grid.svg` | Azure Event Grid | `10206-icon-service-Event-Grid-Topics.svg` |
| `azure/event_stream.svg` | Azure Event Hubs | `00039-icon-service-Event-Hubs.svg` |
| `azure/expressroute.svg` | Azure ExpressRoute | `10079-icon-service-ExpressRoute-Circuits.svg` |
| `azure/file_storage.svg` | Azure Files | `10838-icon-service-Storage-Azure-Files.svg` |
| `azure/firewall.svg` | Azure Firewall | `10084-icon-service-Firewalls.svg` |
| `azure/alerts.svg` | Azure Monitor alerts | `00002-icon-service-Alerts.svg` |
| `azure/communication_services.svg` | Azure Communication Services | `00968-icon-service-Azure-Communication-Services.svg` |
| `azure/foundry.svg` | Microsoft Foundry | `035746832-icon-service-AI-Foundry.svg` |
| `azure/foundry_models.svg` | Microsoft Foundry model | `038470614-icon-service-Foundry-Models.svg` |
| `azure/foundry_project.svg` | Microsoft Foundry project | `036509415-icon-service-Foundry-Project.svg` |
| `azure/local_network_gateway.svg` | Azure local network gateway | `10077-icon-service-Local-Network-Gateways.svg` |
| `azure/function.svg` | Azure Functions | `10029-icon-service-Function-Apps.svg` |
| `azure/gateway_connection.svg` | Azure VPN or ExpressRoute connection | `10081-icon-service-Connections.svg` |
| `azure/in_memory_cache.svg` | Azure Managed Redis | `03675-icon-service-Azure-Managed-Redis.svg` |
| `azure/key_value_database.svg` | Azure Cosmos DB for NoSQL | `10121-icon-service-Azure-Cosmos-DB.svg` |
| `azure/load_balancer.svg` | Azure Load Balancer | `10062-icon-service-Load-Balancers.svg` |
| `azure/log_store.svg` | Azure Monitor Log Analytics workspace | `00009-icon-service-Log-Analytics-Workspaces.svg` |
| `azure/logic_app.svg` | Azure Logic Apps | `02631-icon-service-Logic-Apps.svg` |
| `azure/machine_learning.svg` | Azure Machine Learning | `10166-icon-service-Machine-Learning.svg` |
| `azure/managed_kubernetes.svg` | Azure Kubernetes Service | `10023-icon-service-Kubernetes-Services.svg` |
| `azure/mysql.svg` | Azure Database for MySQL | `10122-icon-service-Azure-Database-MySQL-Server.svg` |
| `azure/nat_gateway.svg` | Azure NAT Gateway | `10310-icon-service-NAT.svg` |
| `azure/network_firewall.svg` | Azure network security group | `10067-icon-service-Network-Security-Groups.svg` |
| `azure/network_interface.svg` | Azure network interface | `10080-icon-service-Network-Interfaces.svg` |
| `azure/object_storage.svg` | Azure Blob Storage | `10780-icon-service-Blob-Block.svg` |
| `azure/postgresql_database.svg` | Azure Database for PostgreSQL Flexible Server | `10131-icon-service-Azure-Database-PostgreSQL-Server.svg` |
| `azure/private_endpoint.svg` | Azure Private Endpoint | `02579-icon-service-Private-Endpoints.svg` |
| `azure/private_link.svg` | Azure Monitor Private Link Scope | `00427-icon-service-Private-Link.svg` |
| `azure/public_ip.svg` | Azure public IP address | `10069-icon-service-Public-IP-Addresses.svg` |
| `azure/publish_subscribe_topic.svg` | Azure Service Bus topics | `10836-icon-service-Azure-Service-Bus.svg` |
| `azure/queue.svg` | Azure Service Bus queues | `10836-icon-service-Azure-Service-Bus.svg` |
| `azure/queue_storage.svg` | Azure Queue Storage | `10840-icon-service-Storage-Queue.svg` |
| `azure/recovery_services.svg` | Azure Recovery Services vault | `00017-icon-service-Recovery-Services-Vaults.svg` |
| `azure/resource_group.svg` | Azure resource group | `10007-icon-service-Resource-Groups.svg` |
| `azure/route_table.svg` | Azure route table | `10082-icon-service-Route-Tables.svg` |
| `azure/secret_store.svg` | Azure Key Vault | `10245-icon-service-Key-Vaults.svg` |
| `azure/serverless_container.svg` | Azure Container Apps | `02884-icon-service-Worker-Container-App.svg` |
| `azure/signalr.svg` | Azure SignalR Service | `10052-icon-service-SignalR.svg` |
| `azure/sql_database.svg` | Azure SQL Database | `10130-icon-service-SQL-Database.svg` |
| `azure/sql_server.svg` | Azure SQL server | `10132-icon-service-SQL-Server.svg` |
| `azure/static_web_app.svg` | Azure Static Web Apps | `01007-icon-service-Static-Apps.svg` |
| `azure/storage_account.svg` | Azure Storage account | `10086-icon-service-Storage-Accounts.svg` |
| `azure/stream_analytics.svg` | Azure Stream Analytics | `00042-icon-service-Stream-Analytics-Jobs.svg` |
| `azure/subnet.svg` | Azure virtual network subnet | `02742-icon-service-Subnet.svg` |
| `azure/synapse.svg` | Azure Synapse Analytics | `00606-icon-service-Azure-Synapse-Analytics.svg` |
| `azure/traffic_manager.svg` | Azure Traffic Manager | `10065-icon-service-Traffic-Manager-Profiles.svg` |
| `azure/virtual_machine.svg` | Azure Virtual Machines | `10021-icon-service-Virtual-Machine.svg` |
| `azure/virtual_network.svg` | Azure Virtual Network | `10061-icon-service-Virtual-Networks.svg` |
| `azure/virtual_network_gateway.svg` | Azure VPN Gateway | `10063-icon-service-Virtual-Network-Gateways.svg` |
| `azure/vm_scale_set.svg` | Azure Virtual Machine Scale Sets | `10034-icon-service-VM-Scale-Sets.svg` |
| `azure/waf.svg` | Azure Web Application Firewall policy | `10362-icon-service-Web-Application-Firewall-Policies(WAF).svg` |
| `azure/workload_identity.svg` | Azure user-assigned managed identity | `10227-icon-service-Managed-Identities.svg` |
| `gcp/agents.svg` | Agent Gateway | `Agents-512-color.svg` |
| `gcp/alloydb.svg` | AlloyDB for PostgreSQL | `AlloyDB-512-color.svg` |
| `gcp/api_gateway.svg` | API Gateway | `cloud_api_gateway.svg` |
| `gcp/apigee.svg` | Apigee | `Apigee-512-color-rgb.svg` |
| `gcp/app_engine.svg` | App Engine | `app_engine.svg` |
| `gcp/bigtable.svg` | Bigtable | `bigtable.svg` |
| `gcp/block_storage.svg` | Google Cloud Hyperdisk | `Hyperdisk-512-color.svg` |
| `gcp/cdn.svg` | Cloud CDN | `cloud_cdn.svg` |
| `gcp/cloud_armor.svg` | Google Cloud Armor | `cloud_armor.svg` |
| `gcp/cloud_build.svg` | Cloud Build | `cloud_build.svg` |
| `gcp/cloud_interconnect.svg` | Cloud Interconnect | `cloud_interconnect.svg` |
| `gcp/cloud_monitoring.svg` | Cloud Monitoring | `cloud_monitoring.svg` |
| `gcp/cloud_router.svg` | Cloud Router | `cloud_router.svg` |
| `gcp/cloud_scheduler.svg` | Cloud Scheduler | `cloud_scheduler.svg` |
| `gcp/cloud_vpn.svg` | Cloud VPN | `cloud_vpn.svg` |
| `gcp/container_registry.svg` | Artifact Registry | `artifact_registry.svg` |
| `gcp/data_warehouse.svg` | BigQuery | `BigQuery-512-color.svg` |
| `gcp/dataflow.svg` | Dataflow | `dataflow.svg` |
| `gcp/dataproc.svg` | Dataproc | `dataproc.svg` |
| `gcp/dns_zone.svg` | Cloud DNS managed zone | `cloud_dns.svg` |
| `gcp/encryption_key.svg` | Cloud KMS key | `key_management_service.svg` |
| `gcp/event_stream.svg` | Managed Service for Apache Kafka | `DataAnalytics-512-color.svg` |
| `gcp/eventarc.svg` | Eventarc | `eventarc.svg` |
| `gcp/file_storage.svg` | Filestore | `filestore.svg` |
| `gcp/function.svg` | Cloud Run functions | `cloud_functions.svg` |
| `gcp/in_memory_cache.svg` | Memorystore for Redis | `memorystore.svg` |
| `gcp/key_value_database.svg` | Firestore | `firestore.svg` |
| `gcp/load_balancer.svg` | Cloud Load Balancing | `cloud_load_balancing.svg` |
| `gcp/log_store.svg` | Cloud Logging bucket | `cloud_logging.svg` |
| `gcp/managed_kubernetes.svg` | Google Kubernetes Engine | `GKE-512-color.svg` |
| `gcp/nat_gateway.svg` | Cloud NAT | `cloud_nat.svg` |
| `gcp/network_connectivity_center.svg` | Network Connectivity Center | `network_connectivity_center.svg` |
| `gcp/network_firewall.svg` | VPC firewall | `cloud_firewall_rules.svg` |
| `gcp/network_security.svg` | Secure Web Proxy | `network_security.svg` |
| `gcp/object_storage.svg` | Cloud Storage | `Cloud_Storage-512-color.svg` |
| `gcp/postgresql_database.svg` | Cloud SQL for PostgreSQL | `CloudSQL-512-color.svg` |
| `gcp/private_service_connect.svg` | Private Service Connect | `private_service_connect.svg` |
| `gcp/publish_subscribe_topic.svg` | Pub/Sub | `pubsub.svg` |
| `gcp/queue.svg` | Cloud Tasks | `cloud_tasks.svg` |
| `gcp/secret_store.svg` | Secret Manager | `secret_manager.svg` |
| `gcp/security.svg` | VPC Service Controls | `security.svg` |
| `gcp/serverless_container.svg` | Cloud Run | `CloudRun-512-color-rgb.svg` |
| `gcp/spanner.svg` | Spanner | `CloudSpanner-512-color.svg` |
| `gcp/subnet.svg` | VPC subnetwork | `virtual_private_cloud.svg` |
| `gcp/vertex_ai.svg` | Vertex AI | `VertexAI-512-color.svg` |
| `gcp/virtual_machine.svg` | Compute Engine | `ComputeEngine-512-color-rgb.svg` |
| `gcp/virtual_network.svg` | Virtual Private Cloud | `virtual_private_cloud.svg` |
| `gcp/workflows.svg` | Workflows | `workflows.svg` |
| `gcp/workload_identity.svg` | Google service account | `identity_and_access_management.svg` |
