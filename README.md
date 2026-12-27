# Archmorph v2

**Drop in any architecture. Get a live model you can reshape, stress and ship.**

> Early development. It works on your computer and is not hosted anywhere. Results are calculated from fixed rules; no AI model is used yet.

| Action | Works today | Planned |
|---|---|---|
| **Capture** | Terraform to a typed graph, with the file and line behind every fact | Diagrams, repositories and plain text |
| **Morph** | Move to AWS, Azure or GCP, make it ready to run AI agents, compare two versions | More services, serverless and cheaper variants |
| **Stress** | What fails when a resource, zone or region is lost | Traffic growth, attack paths, cost targets |
| **Ship** | Terraform starting point and a decision record, through REST | Checked Terraform, reports, pull requests |

The mapping catalog is small. When a design moves to another cloud, a resource type that the catalog does not know is marked "unsupported" and is not guessed.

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

A2A agents can discover Archmorph at `http://localhost:8000/.well-known/agent-card.json`
and send JSON-RPC requests to `http://localhost:8000/a2a`. Set `A2A_PUBLIC_URL` to the
public HTTP(S) origin when deploying elsewhere; the Agent Card is not signed yet.
Send a structured data part shaped like
`{"skill":"export_terraform","input":{"graph":{"nodes":[],"connections":[]}}}`.
The card lists the available skills and their input examples. Requests wait for a result;
task data is kept only for the duration of that request. Tasks cannot be retrieved or
listed afterwards, and asynchronous requests are not supported.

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
