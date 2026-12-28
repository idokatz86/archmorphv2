---
name: iac-modules
description: "Write, generate or review Terraform for AWS, Azure and Google Cloud using maintained modules. Use for module choice, provider versions, validation, policy checks and safe generated infrastructure code."
metadata:
  last-verified: "2026-12-28"
---

# Infrastructure as code with maintained modules

## Choosing a module

1. Is a module needed? For one or two resources, plain Terraform is easier to read.
2. Prefer the provider's or a well-known maintainer's module. Check its last release and open issues.
3. Pin an exact version. Read its defaults for public access, encryption, logging and cost.

| Cloud | Look first at |
|---|---|
| Azure | Azure Verified Modules marked **Available**. Orphaned ones get only essential fixes; never start with a Deprecated one |
| AWS | `terraform-aws-modules` (community maintained) and AWS's own modules |
| Google Cloud | `terraform-google-modules` and Cloud Foundation Fabric |

## Versions checked

| Tool | Version |
|---|---|
| Terraform | 1.17.3 |
| `hashicorp/azurerm` | 5.16.0 |
| `hashicorp/aws` | 6.75.0 |
| `hashicorp/google` | 8.12.0 |

Set `required_version`, limit providers to a major version and commit `.terraform.lock.hcl`. Read the release notes, for minor versions too. Models often write arguments from older versions; trust the validator and the documentation, not memory.

## Checks, in order

```bash
terraform fmt -check -recursive
terraform init -backend=false -input=false
terraform validate
```

Then a policy scan such as Checkov or Trivy, then `terraform plan` against a real environment.

What each one proves:

- **validate:** the configuration is consistent. It does not contact the cloud.
- **policy scan:** known bad settings are absent.
- **plan:** the provider accepts it for that account today. The apply can still fail.

Never call generated code "valid" beyond the check that really ran. A valid PostgreSQL server is still wrong for a system that needs MySQL.

The three large providers together take about 1 GB of disk. Validate in CI, not inside a small web container.

## Generated infrastructure code

- Generate from the typed graph, not from free text.
- Treat it as untrusted. `terraform init` downloads code and `plan` can execute it through providers and data sources, so run both in a sandbox without cloud credentials unless needed.
- Allow only approved providers and modules. Reject `local-exec`, `remote-exec` and the `external` data source.
- Turn missing decisions into variables with a clear description, not guesses.
- Do not copy sizes or settings from one cloud to another. Turn passwords and keys into variables, and never into output.
- Check that every resource type exists in the provider's documentation. Models invent them, and tests that were written with them pass.

## Defaults

Workload identity, encryption, private data services, tags for owner and environment, logging and deletion protection on data. Remote state with locking and restricted access, because state can contain secrets. Use ephemeral values for secrets where the provider supports them.

## OpenTofu

It has its own registry and can encrypt state and plans. Before switching, back up the state and compare the plans of both tools.

## Sources

- [Azure Verified Modules](https://azure.github.io/Azure-Verified-Modules/)
- [AVM module lifecycle](https://azure.github.io/Azure-Verified-Modules/specs/shared/module-lifecycle/)
- [terraform-aws-modules](https://registry.terraform.io/namespaces/terraform-aws-modules)
- [terraform-google-modules](https://github.com/terraform-google-modules)
- [OpenTofu migration](https://opentofu.org/docs/intro/migration/migration-guide/)
- [Terraform releases](https://github.com/hashicorp/terraform/releases)
