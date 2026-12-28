---
name: copilot-cloud-agents
description: "Set up and run GitHub Copilot cloud agents well. Use for writing agent tasks, custom agents, skills, setup steps, Agent Merge, automations, agent permissions, credits and unattended pull requests."
metadata:
  last-verified: "2026-12-28"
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

**Model:** `model` in an agent file takes one name, such as `claude-opus-5.5`. Tested with Copilot CLI 1.0.129: an unknown name gives no error, and another model does the work. Check names automatically. Without `model`, the default is used; a cloud task started where there is no model picker uses Auto. VS Code also accepts an ordered list and `model-policy: required`. On GitHub.com an assigned issue did use the model from the agent file.

**Follow-up work:** a plain `@copilot` comment runs the default agent on an automatic model, not the agent that wrote the pull request. To keep both, start a task on the same branch: `POST /agents/repos/OWNER/REPO/tasks` with `prompt`, `custom_agent`, `base_ref` and `head_ref`. Give one small portion at a time and ask for a push after each point, because a session can end before a long list is done. `timeout-minutes` in the setup steps job limits the whole session: use 59, the maximum. A session that ran out shows `timed_out` in the tasks API and nothing in the pull request.

`argument-hint` and `handoffs` work in VS Code and are ignored on GitHub.com. Setup steps apply to sessions on GitHub Actions, not to cloud sandboxes.

## Starting work

Assign an issue to Copilot, use the Agents tab, or run:

```bash
gh agent-task create -F task.md --custom-agent backend-master -R OWNER/REPO
```

Avoid running tasks in parallel that edit the same files. Start a task only when everything it depends on is on the default branch; an agent that cannot find it stops or builds a duplicate.

For interfaces, give the agent a reference page it can open in a browser. A description alone gives a generic form.

## Limits to design around

- The agent works on one branch at a time: its own, or the branch of the pull request where you mention it. It cannot mark its pull request ready, approve it or merge it.
- By default, workflows on its pull requests wait for approval. Keep that on. A read-only token in today's workflow is not enough, because a pull request can edit the workflow to ask for write access. Tests, dependencies and settings in the pull request also run as code, so look at all of it before giving a run any access. For unattended work, let trusted code on the default branch start the run after it has checked that no protected file changed.
- **Agent Merge** can fix failing checks and conflicts, answer reviews and address code scanning alerts. It does not merge. A pull request policy turns it on for everyone's pull requests, including yours, and charges the author's credits.
- **Code review** by Copilot normally only comments. It reads instructions and skills from the pull request's own branch, so protect those files.
- **An open code scanning alert can block a merge while every check looks green.** Read the message of the refused merge.
- **Automations** need a private or internal repository. In a public one, use GitHub Agentic Workflows (generally available since 28 October 2026) or ordinary Actions.
- A firewall restricts outbound access on GitHub's runners. Self-hosted runners need their own controls.

## Unattended merging

Merge only when all of this is true, checked by code that runs from the default branch:

1. The pull request was opened by the real Copilot app and the task came from a trusted person. The author's name is not proof: it can be the person who started the task.
2. The agent has finished, and the reviewed commit is the current one.
3. Required checks passed on that exact commit.
4. No protected file changed: workflows, agent instructions, evaluation answers, deployment, the container file, the access check and the instructions for a model. Test that the protection really blocks; GitHub's code owner rule did not in this repository.
5. The default branch is healthy.

Also have an off switch, a limit on attempts, an automatic revert, and a message to a person when a merge is refused.

## Cost

Sessions use AI credits and Actions minutes; standard runners are free for public repositories. Check whose plan pays, and set a budget that stops at its limit.

## Sources

- [Copilot on GitHub](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-on-github)
- [Custom agent configuration](https://docs.github.com/en/copilot/reference/custom-agents-configuration)
- [Agent environment](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/customize-the-agent-environment)
- [Agent Merge](https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/watch-and-fix-pull-requests)
- [Agent tasks API](https://docs.github.com/en/rest/agent-tasks/agent-tasks)
- [Changing the model for cloud agents](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/changing-the-ai-model)
- [VS Code custom agent files](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference)
- [Code scanning in rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets#require-code-scanning-results)
- [Agentic Workflows](https://github.blog/changelog/2026-10-28-github-agentic-workflows-generally-available/)
- [Automations](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/about-automations)
- [Risks and mitigations](https://docs.github.com/en/copilot/concepts/security-governance-and-network-settings/risks-and-mitigations)
