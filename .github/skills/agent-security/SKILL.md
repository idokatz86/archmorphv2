---
name: agent-security
description: "Secure AI agents, tools, memory and agent identity. Use for threat modelling an agent, prompt injection, tool permissions, MCP or A2A security reviews, Entra Agent ID, approvals and agent incidents."
metadata:
  last-verified: "2026-12-28"
---

# Agent security

## Assume the model can be tricked

Any text the model reads may contain instructions: web pages, files, issues, tool descriptions, tool results, memory, other agents. Prompts and filters lower the odds. **Security comes from limiting what the agent is able to do.**

## The dangerous combination

An agent is at serious risk of leaking data when it has all three:

1. access to private data
2. exposure to untrusted content
3. a way to send information out

Remove one, or put strong enforcement between them. Remember the quiet exits: image links, URLs, commit messages, logs.

## OWASP Top 10 for Agentic Applications (2026)

| Risk | First control |
|---|---|
| ASI01 Agent goal hijack | Separate instructions from data; restrict actions after reading untrusted content |
| ASI02 Tool misuse and exploitation | Narrow tools, argument checks, server-side policy |
| ASI03 Identity and privilege abuse | Own identity, short-lived scoped tokens, no shared credentials |
| ASI04 Agentic supply chain vulnerabilities | Pin and review servers, skills, models and packages |
| ASI05 Unexpected code execution (RCE) | Isolated sandbox with restricted network |
| ASI06 Memory and context poisoning | Record source, separate tenants, expire, allow review |
| ASI07 Insecure inter-agent communication | Authenticate both sides, verify signed cards, validate messages |
| ASI08 Cascading failures | Limits, circuit breakers, isolation |
| ASI09 Human-agent trust exploitation | Show evidence and real effects before approval |
| ASI10 Rogue agents | Inventory, monitoring, off switch |

## Identity

- One identity per agent, with a named person responsible for it.
- When acting for a user, use delegated access, so the result is never more than both the user and the agent may do.
- **Microsoft Entra Agent ID** is generally available for creating and governing agent identities. Dynamic agent risk, local agent sign-in and Client ID Metadata Document support were in preview when checked.

## Approvals

Ask by consequence: money, deletion, publishing, permission changes, sending data outside. Show the exact action and target, taken from the real request and not from the model's summary. Bind the approval to that action, once.

## Test it

- Plant instructions in every input the agent reads.
- Try to reach another user's data, tasks and files, and to send data out.
- Ask for each forbidden action directly, indirectly and through another agent.
- Confirm that the block happens outside the model.
- Send the largest and the most awkward input that is allowed. A small file can freeze a parser.

## Agents that write code

The agent must not be able to change what judges it. Protect the workflows, the tests of the access check, the access check itself, evaluation answers, the container file and the instructions given to a model. If a person and an AI use the same login, nobody can prove who approved a change. Give the AI its own identity.

## Sources

- [OWASP Top 10 for Agentic Applications 2026](https://genai.owasp.org/top-10-for-agentic-applications-2026/)
- [What's new in Microsoft Entra Agent ID](https://learn.microsoft.com/en-us/entra/agent-id/whats-new-agent-id)
- [NIST AI Risk Management Framework](https://www.nist.gov/itl/ai-risk-management-framework) (1.0; the December 2026 update is a draft)
- [The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)
- [GitHub: cloud agent risks and mitigations](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/risks-and-mitigations)
