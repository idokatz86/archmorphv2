# Archmorph v2

**Drop in any architecture. Get a live model you can reshape, stress and ship.**

> Early development. It runs on your computer, and a private preview runs in Azure. An AI model reads pictures and descriptions, and proposes designs. Everything else is calculated from fixed rules.

| Action | Works today | Planned |
|---|---|---|
| **Capture** | Terraform, a picture or a description to a typed graph, with the source of every fact. Or say what you want and get a proposed design | Repositories, PDF, regions from pictures |
| **Morph** | Move to AWS, Azure or GCP, make it ready to run AI agents, compare two versions | More services, serverless and cheaper variants |
| **Stress** | What fails when a resource, zone or region is lost, what an attacker can reach, what does not grow with traffic. Check promises (`POST /api/promises/check`, `check_promises` over MCP and A2A): what must always hold, answered as holds, broken with the shortest way, or cannot tell with the missing fact | Cost targets |
| **Ship** | Terraform starting point and a decision record. Save and open a design as a file | Checked Terraform, reports, pull requests |

The mapping catalog is small. When a design moves to another cloud, a resource type that the catalog does not know is marked "unsupported" and is not guessed.

- [Product](docs/product.md)
- [Roadmap](docs/roadmap.md)
- [Architecture](docs/architecture.md)
- [Design](docs/design/README.md)
- [How agents build this](docs/autopilot.md)

## Run it

Needs [uv](https://docs.astral.sh/uv/) and Node.js 26.

```bash
cd web && npm ci && npm run build && cd ..
cd server && uv run uvicorn archmorph.app:app --reload
```

Open <http://localhost:8000>.

Designing from a wish, and diagram and description capture, use the `capture` model deployment through Entra
authentication. Set `ARCHMORPH_MODEL_ENDPOINT` to the Azure AI endpoint and
provide an Azure identity with access to that deployment. [infra/README.md](infra/README.md) creates one, and
[evals/live](evals/live/README.md) measures how well it reads. Without the endpoint,
the rest of the server works but these routes return 503. They do not
store inputs. Model output is checked against the catalog and graph limits.

MCP clients can connect over Streamable HTTP at `http://localhost:8000/mcp`.
Set `MCP_ALLOWED_HOSTS` to a comma-separated list of accepted host headers when deploying
under another hostname. Requests with an `Origin` header are rejected by default.

`capture_terraform`, `capture_diagram`, and `capture_description` return
`structuredContent` with separate `graph` and `warnings` fields. Pass
`structuredContent.graph` unchanged as the `graph` argument to another tool, or as
`before` or `after` for `compare_graphs`. `move_to_cloud` and `make_agent_ready`
return their updated graph under the same key. Keep the warnings alongside the
graph, not inside it; the capture tools' text summaries show the count and up to
three warnings. `design_system` adds a `design` field with what it assumed and asks; to change
a design, pass its graph as `current` and that field as `notes`.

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
graph's `assessment`, the morphed `graph`, the risks and controls for
`added` parts, the needs `covered` by a part that is new for another reason or was
there before, the parts that `access` can be given to (`can_use`), and the parts that
agents reach anyway through links that were there before (`already_reached`).
Added parts are current products of that cloud, such as Microsoft Foundry or Amazon
Bedrock AgentCore; only the human approval is general. Connections from gateways and approval steps to application
nodes are rebuilt from the requested access, including observed or stated
connections. Other paths from an agent runtime must reach their first application
node through a gateway, and through an approval step for writes, or are rejected
with 422. Dependencies beyond that first application node are preserved.

The assessment recognizes design elements by kind and cloud; it does not
verify that controls are implemented. A product in the design counts as the part
it provides in its own cloud, such as Amazon Bedrock AgentCore Runtime, a
Microsoft Foundry project or Gemini platform Agent Runtime as the agent runtime,
AgentCore Gateway or Google Agent Gateway as the tool gateway, and AgentCore
Memory as agent memory. Azure API Management counts as the tool gateway only when an agent
runtime sends requests to it. The attack test uses the same gateways. Morphing reuses these products
instead of adding another part. A product keeps the links of its design; only
links to the selected nodes and access links that morphing added before are
rebuilt, and every path from a runtime to a selected node must still pass the
gateway. The added elements describe a design,
not deployed resources or Terraform.

## Licence

MIT, except the [product icons](web/public/icons/README.md), which belong to Microsoft, AWS and Google. The successor to [Archmorph](https://github.com/idokatz86/Archmorph).
