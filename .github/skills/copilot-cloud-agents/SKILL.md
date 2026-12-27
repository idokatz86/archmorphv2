---
name: copilot-cloud-agents
description: "Set up and run GitHub Copilot cloud agents well. Use for writing agent tasks, custom agents, skills, setup steps, Agent Merge, automations, agent permissions, credits and unattended pull requests."
metadata:
  last-verified: "2026-12-27"
---

# GitHub Copilot cloud agents

## Write a task that can finish

- **Outcome:** what works afterwards.
- **Acceptance criteria:** checkable, including failure and empty cases.
- **How to check:** exact commands.
- **Out of scope:** what to leave alone.

Good tasks touch one area and fit in one pull request. Keep architecture decisions, unclear requirements and sensitive changes with people. If two attempts fail, fix the task instead of repeating it.

## Where instructions go

| File | Purpose |
|---|---|
| `AGENTS.md` | Rules and commands for everyone. Copilot code review reads it too |
| `.github/agents/*.agent.md` | Roles. File names allow only letters, digits, `.`, `-` and `_`. Prompt limit 30,000 characters |
| `.github/skills/<name>/SKILL.md` | Knowledge loaded when relevant. Copilot code review uses these too |
| `.github/workflows/copilot-setup-steps.yml` | Installs tools. The job must be called `copilot-setup-steps` and be on the default branch |

`argument-hint` and `handoffs` work in VS Code and are ignored on GitHub.com. Setup steps apply to sessions on GitHub Actions, not to cloud sandboxes.

## Starting work

Assign an issue to Copilot, use the Agents tab, or run:

```bash
gh agent-task create -F task.md --custom-agent backend-master -R OWNER/REPO
```

Avoid running tasks in parallel that edit the same files.

## Limits to design around

- The agent pushes only to its own branch. It cannot mark its pull request ready, approve it or merge it.
- By default, workflows on its pull requests wait for approval. Keep that on. A read-only token in today's workflow is not enough, because a pull request can edit the workflow to ask for write access. For unattended work, let trusted code on the default branch start the run after it has checked that no workflow file changed.
- **Agent Merge** fixes failing CI and conflicts. It does not merge. Auto-merge is separate.
- **Automations** need a private or internal repository. In a public one, use GitHub Agentic Workflows or ordinary Actions.
- Outbound network access is restricted by a firewall.

## Unattended merging

Merge only when all of this is true, checked by code that runs from the default branch:

1. The author is the real Copilot app and the task came from a trusted person.
2. The agent has finished, and the reviewed commit is the current one.
3. Required checks passed on that exact commit.
4. No protected file changed: workflows, agent instructions, evaluation answers, deployment.
5. The default branch is healthy.

Also have an off switch, a limit on attempts and an automatic revert.

## Cost

Sessions use AI credits and Actions minutes; standard runners are free for public repositories. Check whose plan pays, and set a budget that stops at its limit.

## Sources

- [Copilot on GitHub](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-on-github)
- [Custom agent configuration](https://docs.github.com/en/copilot/reference/custom-agents-configuration)
- [Agent environment](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/customize-the-agent-environment)
- [Agent Merge](https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/watch-and-fix-pull-requests)
- [Automations](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/about-automations)
- [Risks and mitigations](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/risks-and-mitigations)
