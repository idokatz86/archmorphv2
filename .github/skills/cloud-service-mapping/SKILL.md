---
name: cloud-service-mapping
description: "Map services between AWS, Azure and Google Cloud through shared capabilities and explain what is not equivalent. Use for migrations, multi-cloud comparison, reading architecture diagrams and building the capability catalog."
metadata:
  last-verified: "2026-12-27"
---

# Cloud service mapping

## Method

1. Name the **capability** and the behaviour the system relies on: ordering, consistency, latency, size limits, failover.
2. Find the candidate in the target cloud.
3. List what differs and whether this system depends on it.
4. Give a verdict: **equivalent for this use**, **works with changes**, or **no equivalent**.
5. Cite the source and date. If a service is not covered, say "unsupported".

## Core services

| Capability | AWS | Azure | Google Cloud |
|---|---|---|---|
| Virtual machines | EC2 | Virtual Machines | Compute Engine |
| Managed Kubernetes | EKS | AKS | GKE |
| Serverless containers | ECS on Fargate | Container Apps | Cloud Run |
| Functions | Lambda | Functions | Cloud Run functions |
| Object storage | S3 | Blob Storage | Cloud Storage |
| Block storage | EBS | Managed Disks | Hyperdisk |
| File storage | EFS | Azure Files | Filestore |
| Relational database | RDS, Aurora | Database for PostgreSQL or MySQL, SQL Database | Cloud SQL, AlloyDB |
| Key-value and document | DynamoDB | Cosmos DB | Firestore, Bigtable |
| In-memory data | ElastiCache | Managed Redis | Memorystore |
| Queue | SQS | Service Bus, Queue Storage | Pub/Sub, Cloud Tasks |
| Publish and subscribe | SNS | Service Bus topics, Event Grid | Pub/Sub |
| Event routing | EventBridge | Event Grid | Eventarc |
| Event streaming | Kinesis Data Streams | Event Hubs | Pub/Sub |
| Workflow | Step Functions | Logic Apps, Durable Functions | Workflows |
| Data warehouse | Redshift | Fabric, Synapse Analytics | BigQuery |
| Load balancing | Elastic Load Balancing | Application Gateway, Load Balancer, Front Door | Cloud Load Balancing |
| CDN | CloudFront | Front Door | Cloud CDN |
| Web firewall | WAF, Shield | Web Application Firewall, DDoS Protection | Cloud Armor |
| Private service access | PrivateLink | Private Link | Private Service Connect |
| Secrets and keys | Secrets Manager, KMS | Key Vault | Secret Manager, Cloud KMS |
| Workforce identity | IAM Identity Center | Entra ID | Cloud Identity |
| Customer identity | Cognito | Entra External ID | Identity Platform |
| Monitoring | CloudWatch, X-Ray | Azure Monitor, Application Insights | Cloud Monitoring, Logging, Trace |
| Agent runtime | Bedrock AgentCore Runtime | Foundry Agent Service | Agent Runtime |

## Not equivalent, even when the table looks tidy

- **Network scope.** A Google Cloud VPC is global. An AWS VPC and an Azure virtual network are regional.
- **Subnets.** AWS subnets belong to one zone. Azure and Google Cloud subnets span the region's zones.
- **Permissions.** AWS combines identity and resource policies. Azure and Google Cloud mainly inherit role assignments down a hierarchy.
- **DynamoDB and Cosmos DB** differ in partitioning, consistency choices, transactions and pricing.
- **SQS, Service Bus and Pub/Sub** differ in ordering, duplicates, message size, retention and delivery.
- **Lambda, Functions and Cloud Run** differ in time limits, concurrency and start-up.

## Current changes to watch

- **Azure Cache for Redis is being retired:** Enterprise tiers on 31 March 2027; Basic, Standard and Premium on 30 September 2028. Use Azure Managed Redis for new designs.
- Google renamed parts of its AI platform in 2026. Check the current name.

## Sources

- [Google Cloud comparison of AWS and Azure services](https://docs.cloud.google.com/docs/get-started/aws-azure-gcp-service-comparison)
- [Azure for AWS professionals](https://learn.microsoft.com/en-us/azure/architecture/aws-professional/)
- [Azure for Google Cloud professionals](https://learn.microsoft.com/en-us/azure/architecture/gcp-professional/)
- [Azure Cache for Redis retirement](https://learn.microsoft.com/en-us/azure/azure-cache-for-redis/retirement-faq)
