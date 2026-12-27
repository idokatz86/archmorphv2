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

MCP clients can connect over Streamable HTTP at `http://localhost:8000/mcp`.
Set `MCP_ALLOWED_HOSTS` to a comma-separated list of accepted host headers when deploying
under another hostname. Requests with an `Origin` header are rejected by default.

API responses include an `X-Request-ID` header. Errors use `application/problem+json`
with `type`, `title`, `status`, `detail`, and a `request_id` matching that header.
Validation errors also include an `errors` list with `field` and `message` entries.

`POST /api/morph/agent-ready` accepts a graph, a `cloud` (`aws`, `azure`, or
`gcp`), and an `access` list such as `[{"node_id": "database", "access": "read"}]`.
Use `write` for access requiring approval. The response includes the original
graph's `assessment`, the morphed `graph`, and the risks and controls for
`added` parts. Connections from gateways and approval steps to application
nodes are rebuilt from the requested access, including observed or stated
connections. Other paths from an agent runtime must reach their first application
node through a gateway, and through an approval step for writes, or are rejected
with 422. Dependencies beyond that first application node are preserved.

The assessment recognizes design elements by kind and cloud; it does not
verify that controls are implemented. The added elements describe a design,
not deployed resources or Terraform.

## Licence

MIT. The successor to [Archmorph](https://github.com/idokatz86/Archmorph).
