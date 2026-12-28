---
name: mcp-and-a2a
description: "Build or review MCP servers, MCP Apps and A2A agents. Use when exposing features to AI clients, designing tools, delegating work between agents, or upgrading from an older MCP or A2A version."
metadata:
  last-verified: "2026-12-28"
---

# MCP and A2A

| | MCP | A2A |
|---|---|---|
| Purpose | Give an AI client tools, data and interface | Let one agent hand a task to another |
| The other side is | A capability you call | An independent agent that decides how to do the work |
| Version checked | 2026-07-28 | 1.0 (maintenance release 1.0.1) |
| Python package | `mcp` 2.4 | `a2a-sdk` 1.4 |
| TypeScript package | `@modelcontextprotocol/server` 2.6 | `@a2a-js/sdk` 1.3 |

## MCP 2026-07-28: what changed

- **Stateless.** The `initialize` handshake and `Mcp-Session-Id` are gone. Each request carries its version, client and capabilities. If state must carry over, a tool returns an explicit handle.
- **Asking the user mid-call** uses Multi Round-Trip Requests: return `input_required`, and the client retries with the answers.
- **`Mcp-Method` and `Mcp-Name` headers** let a gateway route and limit without reading the body.
- **List results** carry `ttlMs` and `cacheScope`. Keep their order stable.
- **Extensions:** Tasks for long work, MCP Apps for interactive screens. Both are optional; check that the client supports them.
- **Authorization:** validate the issuer (RFC 9207). Prefer Client ID Metadata Documents. Dynamic Client Registration is deprecated but still allowed.
- **Deprecated:** Roots, Sampling, Logging and HTTP+SSE. Do not use them in new work.

The Python SDK's v2 server class is `MCPServer`; in TypeScript it is `McpServer`. Examples that use `FastMCP` from the official SDK are from v1.

## Designing tools

- Aim for a handful. One tool per user intention, not per endpoint.
- Name it as verb and object. Say when to use it and when not to.
- Small typed inputs with enums and limits. Return compact structured results, with a handle or link to the full data.
- **What one tool returns, the next must accept.** Test the whole chain with unchanged output.
- Refuse unknown arguments and name the allowed ones. Some SDKs drop them silently, and the result is then wrong.
- If the input was read incompletely, repeat that in every later answer that depends on it. Otherwise the assistant turns a partial reading into a confident claim.
- Errors say what was wrong and what to try.
- Mark read-only and destructive tools, but enforce permission on the server. Annotations are hints.
- Test with a real model: does it pick the right tool and recover from errors?

## A2A

- Publish an Agent Card at `/.well-known/agent-card.json` describing skills, interfaces and authentication. Sign it, and verify the signatures of others.
- Model work as a task with clear states. A refused or failed request must not end as completed. Support cancel and resume, or say that you do not.
- Keep each caller's tasks private: reading, listing and cancelling. If nothing needs to be kept, keep nothing.
- Share only what the other agent needs. Treat its output as untrusted.

## Security

- Audience-bound tokens. Never pass a client's token on to another service.
- Check authorization on every call and every object.
- Descriptions, results and cards from others are untrusted text.
- Deny private and metadata addresses by default, and check again after redirects and name lookups.
- Pin and review third-party servers. A server can change its tools after you approve it.

## Sources

- [MCP 2026-07-28 specification](https://modelcontextprotocol.io/specification/2026-07-28)
- [MCP 2026-07-28 release notes](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- [MCP Apps](https://modelcontextprotocol.io/extensions/apps/overview)
- [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/)
- [MCP security best practices](https://modelcontextprotocol.io/specification/2026-07-28/basic/security_best_practices)
- [A2A specification](https://a2a-protocol.org/latest/specification/)
- [A2A Python SDK](https://github.com/a2aproject/a2a-python)
