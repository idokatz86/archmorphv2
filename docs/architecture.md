# Architecture

Simple on purpose. Adding a service, database or framework needs an issue that explains why the current design cannot do the job.

This is the target design. The operations, the catalog, REST and the web app exist. The database, AI models, Terraform validation and policy checks do not exist yet, so nothing is saved.

```mermaid
flowchart LR
  web[Web app] --> ops
  rest[REST] --> ops
  mcp[MCP] --> ops
  a2a[A2A] --> ops
  ops[Operations<br/>capture, morph, stress, compare, ship] --> graph[(Graph<br/>PostgreSQL)]
  ops --> catalog[Capability catalog]
  ops --> models[Models by role]
  ops --> tools[Terraform, policy checks]
```

## Decisions

| Decision | Reason |
|---|---|
| One typed graph is the source of truth | Diagrams, cost, Terraform and reports cannot disagree |
| Services map to shared capabilities, then to a target cloud | Any-to-any without six separate translators |
| One set of operations behind four channels | No channel has its own business logic |
| One container, one PostgreSQL database | V1 grew to about 88,000 lines of backend code; v2 must stay understandable |
| Python, FastAPI, Pydantic; React, TypeScript, React Flow | Lets us port v1's mapping catalog and pricing code |
| Terraform first | One IaC language covers all three clouds |

## Layout

| Path | Holds |
|---|---|
| `server/src/archmorph/` | API and operations |
| `web/src/` | Web app |
| `evals/cases/`, `evals/answers/` | Held-out architectures and their known answers |
| `scripts/` | Repository automation |

## Models

Code asks for a **role**, never a model name. One configuration file will map roles to models. The `model-selection` skill has the starting mapping and how to change it.

## Trust boundaries

- Uploads, repository contents, catalog text, model output and tool descriptions are untrusted.
- Generated Terraform is text. The server validates it and never applies it.
- MCP and A2A are read-only by default. Writing anywhere, such as opening a pull request, needs explicit user consent.
