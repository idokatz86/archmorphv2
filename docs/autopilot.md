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

## When it stops

- **`main` breaks:** it opens a pull request that reverts the last automatic merge, opens an issue for the owner and pauses.
- **CI fails three times on one pull request:** it adds `needs-human` and asks for help. Remove the label to resume. It asks again after three more failures.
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
- Two changes can pass separately and fail together. CI on `main` catches that, and the conductor reverts it.
