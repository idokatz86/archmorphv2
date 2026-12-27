# Archmorph v2

**Drop in any architecture. Get a live model you can reshape, stress and ship.**

> Early development. The repository currently holds the foundation: a health-check server, an empty web shell, the build rules and the agent team. The product features below are planned, not shipped.

| Action | What it will do |
|---|---|
| **Capture** | Turn a diagram, Terraform, a repository or a description into one typed graph, with the source of every fact |
| **Morph** | Redesign it for AWS, Azure or GCP, or make it ready to run AI agents safely, and compare variants |
| **Stress** | Answer "kill this region", "10x traffic", "attack this" and "cut cost 30%" |
| **Ship** | Export Terraform, decision records and reports, or open a pull request |

Every action will be available in the web app, REST, MCP and A2A.

- [Product](docs/product.md)
- [Architecture](docs/architecture.md)
- [How agents build this](docs/autopilot.md)

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Node.js 26.

```bash
cd web && npm ci && npm run build && cd ..
cd server && uv run uvicorn archmorph.app:app --reload
```

Open <http://localhost:8000>.

API responses include an `X-Request-ID` header. Errors use `application/problem+json`
with `type`, `title`, `status`, `detail`, and a `request_id` matching that header.
Validation errors also include an `errors` list with `field` and `message` entries.

## Licence

MIT. The successor to [Archmorph](https://github.com/idokatz86/Archmorph).
