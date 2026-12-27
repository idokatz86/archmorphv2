---
name: agent-architecture
description: "Design systems that contain AI agents, or make an existing system ready for them. Use when choosing between code, workflow and agent, or when designing agent identity, tools, memory, sandboxing, approvals, tracing and limits."
metadata:
  last-verified: "2026-12-27"
---

# Agent architecture

## Choose the least autonomy that works

1. **Code** when the rules are known.
2. **One model call** to read, classify, extract or explain.
3. **Workflow** when the steps are known and some need judgement. Code owns the order.
4. **One agent** when the steps cannot be known in advance.
5. **Several agents** only when they need different permissions, separate contexts, true parallel work or different owners.

Move up only when an evaluation shows the simpler level fails.

## Agent-ready checklist

| Part | What must be true |
|---|---|
| Identity | Each agent has its own identity and a responsible owner. It never borrows a person's credentials. |
| Tools | Few, narrow, typed. Reading is separate from writing. Calls pass through a point that enforces policy. |
| Execution | Generated code runs in an isolated, short-lived sandbox with restricted outbound network. |
| State | Progress is saved. A restart does not repeat side effects. |
| Memory | Each item has an owner, source, expiry and a way to delete it. Untrusted content is not stored as instruction. |
| Approval | Consequential or irreversible actions wait for a person, who sees exactly what will happen. |
| Limits | Steps, time, tokens, money and concurrency are capped. There is an off switch. |
| Evidence | Every model call, tool call and decision can be traced. |
| Quality | An evaluation set runs before each change of prompt, tool or model. |

## Making an existing system agent-ready

1. Find the actions worth delegating and what each could damage.
2. Put a clean API in front of them, with authorization on the server.
3. Expose a small set as tools, reading first.
4. Add identity, policy, tracing and limits before write access.
5. Start with a person approving. Relax by evidence, one action at a time.

## Managed platforms

| Need | AWS | Azure | Google Cloud |
|---|---|---|---|
| Agent runtime | Bedrock AgentCore Runtime | Foundry Agent Service, hosted agents | Agent Runtime |
| Tool access | AgentCore Gateway | Foundry Toolboxes | Agent Gateway and Registry |
| Agent identity | AgentCore Identity | Entra Agent ID | IAM agent identity |
| Policy | AgentCore Policy (Cedar) | Entra Conditional Access, tool policies (preview) | IAM, Principal Access Boundary |

Status, regions and names change often. Check before you recommend one.

## Common mistakes

- An agent where a function would do
- One agent with every tool and permission
- Security rules written only in the prompt
- Unlimited retries
- No answer to "who approved this?"

## Sources

- [AWS Well-Architected Agentic AI Lens](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentic-ai-lens.html)
- [Azure Well-Architected AI workloads](https://learn.microsoft.com/en-us/azure/well-architected/ai/)
- [Google Cloud: choose agentic AI components](https://docs.cloud.google.com/architecture/choose-agentic-ai-architecture-components)
- [Foundry Agent Service, Ignite 2026](https://devblogs.microsoft.com/foundry/whats-new-in-foundry-agent-service-at-ignite-2026/)
- [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
