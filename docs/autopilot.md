# How agents build this

People decide what to build. Copilot cloud agents write the code. Code checks the result.

## The path of a change

1. The owner opens an issue with checkable acceptance criteria and adds the `autopilot` label.
2. The issue goes to Copilot with the matching agent, such as `backend-master`.
3. Copilot opens a draft pull request. GitHub holds CI back until someone approves it. The conductor starts it if no protected file changed.
4. Agent Merge can fix failing checks and conflicts.
5. The **merge conductor** merges the pull request when every rule below is met.

## When the conductor merges

All of these must be true:

- The Copilot cloud agent opened it, and it closes an `autopilot` issue opened by the owner. GitHub may show the owner as the author, so the conductor checks which app opened it.
- The agent has finished, and Copilot has reviewed the latest commit.
- `ci-ok` passed on that commit, and no other check is failing or still running.
- There are no unresolved comments and no requested changes.
- No protected file changed. The list is in [CODEOWNERS](../.github/CODEOWNERS).
- `main` is healthy.

It starts when a task is assigned and watches while agent pull requests are open. It merges one pull request at a time, then waits for `main` to pass.

## The task queue

The queue starts work when nobody is there. The owner adds `lane:web` or `lane:server` to an `autopilot` issue whose text names the agent as ``**Agent:** `fe-master` ``. [scripts/task_queue.py](../scripts/task_queue.py) then does this:

- Each lane works on one issue at a time, lowest number first. The next one starts after the merge, when `main` is healthy.
- It sends the same agent back to its branch when checks fail, comments are open, the branch conflicts or the session ran out of time. After five sessions it adds `needs-human` and that lane stops.
- It closes a Copilot review comment when the agent answered it or changed those lines, **and** Copilot has reviewed a newer commit. A comment from a person stays open.
- It starts at most 24 sessions in 24 hours. The issue **Autopilot status** shows where each lane is.

**Off switch:** set the repository variable `TASK_QUEUE` to `off`. Running sessions finish; no new ones start.

Setup: an environment `task-queue` that only `main` can use, with the secret `AGENT_TASKS_TOKEN`. This is a fine-grained personal token for this repository with one permission, **Agent tasks: read and write**. GitHub accepts no app token for starting agents. The token expires, and the status issue says so when it is refused.

## When it stops

- **`main` breaks:** it runs the failed checks again once, because a shared machine can be slow. If they fail again, it opens a pull request that reverts the last automatic merge, opens its task again, opens an issue for the owner and pauses.
- **CI fails three times on one pull request outside the task queue:** it adds `needs-human` and asks for help. Remove the label to resume. It asks again after three more failures.
- **Off switch:** set the repository variable `AUTOPILOT_MERGE` to `off`. A running watch stops within about ten minutes. To stop at once, also cancel the running **Merge conductor** workflow.

The conductor always runs from `main`, so a pull request cannot change the rules that judge it. A second required check, `protected-files`, also runs from `main` and fails when a protected file changes. Only the owner can merge such a pull request, by deliberately bypassing the rule. GitHub's code owner rule is on too, but a test showed that it does not block merging here, so nothing relies on it.

## One-time setup

The conductor needs its own GitHub App, because a merge made with the standard Actions token does not start CI on `main`.

1. Create a GitHub App owned by the repository owner. Turn the webhook off.
2. Repository permissions: **Actions** write (to start held CI), **Checks** read, **Contents** write, **Issues** write, **Pull requests** write.
3. Install it on this repository only.
4. Save the app's client ID as the variable `CONDUCTOR_CLIENT_ID` and a private key as the secret `CONDUCTOR_PRIVATE_KEY`, both in the `merge-conductor` environment.
5. Leave **Settings > Copilot > Cloud > Require approval for workflow runs** on. Without it, a pull request could change a workflow, give itself write access and run before anyone looks.
6. Set `AUTOPILOT_MERGE` to `dry-run`, read the log of a run, then set it to `on`.

## Known limits

- If GitHub refuses to start held CI, click **Approve and run workflows** on the pull request.
- Copilot code review often finds new, rarer cases on every round. It cannot tell when to stop, so a person sometimes has to resolve a comment or move it to an issue.
- Agent Merge does not reliably fix conflicts. Asking `@copilot` in a comment does. A comment runs the default agent, though. Larger follow-up work starts as a task that names the agent and the branch.
- Automated checks can miss a bad design. Read the merged changes regularly.
- An agent can still write weak tests in unprotected test files. Code review and the evaluation set are the defence.
- The queue trusts the agent's answer to a review comment once a newer commit has been reviewed. A wrong answer can slip through. Read the merged changes.
- Two changes can pass separately and fail together. CI on `main` catches that, and the conductor reverts it.
