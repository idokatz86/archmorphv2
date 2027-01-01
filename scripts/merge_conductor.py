"""Merge finished Copilot pull requests that pass every check.

Runs only from main (see .github/workflows/merge-conductor.yml), so a pull request can
never change the rules that judge it. Uses the standard library and the gh CLI.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CODEOWNERS = Path(__file__).resolve().parents[1] / ".github" / "CODEOWNERS"
AGENT = "copilot-swe-agent"
REVIEWER = "copilot-pull-request-reviewer"
REQUIRED_CHECK = "ci-ok"
TASK_LABEL = "autopilot"
QUEUE_LABEL = "lane:"  # the task queue sends the agent back itself, and has its own limit
HUMAN_LABEL = "needs-human"
BROKEN_LABEL = "main-broken"
MAX_FAILED_RUNS = 3
WATCH_SECONDS = 75
IDLE_ROUNDS = 6
GOOD_CONCLUSIONS = {"success", "neutral", "skipped"}

PULLS_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: 50, orderBy: {field: CREATED_AT, direction: ASC}) {
      nodes {
        id databaseId number isDraft isCrossRepository baseRefName headRefName headRefOid mergeable
        author { login __typename }
        labels(first: 50) { nodes { name } }
        closingIssuesReferences(first: 10) {
          nodes { number author { login } labels(first: 50) { nodes { name } } }
        }
        commits(last: 1) { nodes { commit { committedDate } } }
        reviews(last: 100) { nodes { state author { login __typename } commit { oid } } }
        reviewThreads(first: 100) { nodes { isResolved } pageInfo { hasNextPage } }
      }
    }
  }
}
"""


@dataclass
class PullRequest:
    number: int
    node_id: str
    author: str
    by_agent: bool
    base: str
    branch: str
    head: str
    draft: bool
    from_fork: bool
    mergeable: str
    labels: set[str]
    has_owner_task: bool
    files: list[str]
    agent_finished: bool
    reviewed_heads: set[str]
    open_threads: bool
    changes_requested: bool
    failed_runs: int  # since a person last removed the needs-human label
    checks: list[dict[str, str]] = field(default_factory=list)
    closes: set[int] = field(default_factory=set)  # the owner's tasks that it closes
    queued: bool = False
    database_id: int = 0
    pushed_at: datetime | None = None


def protected_paths(text: str) -> list[str]:
    paths = [line.split()[0] for line in text.splitlines() if line.strip()[:1] not in ("", "#")]
    for path in paths:
        if not path.startswith("/") or any(c in path for c in "*?[!"):
            raise ValueError(f"unsupported CODEOWNERS pattern: {path}")
    return [path[1:] for path in paths]


def is_protected(file: str, protected: list[str]) -> bool:
    return any(file.startswith(p) if p.endswith("/") else file == p for p in protected)


def blockers(pr: PullRequest, protected: list[str], app: str, main_healthy: bool) -> list[str]:
    """Return every reason this pull request must not be merged now."""
    found = []
    is_revert = pr.author == f"{app}[bot]"
    if pr.base != "main" or pr.from_fork:
        found.append("not a same-repository pull request to main")
    if HUMAN_LABEL in pr.labels:
        found.append(f"labelled {HUMAN_LABEL}")
    if not is_revert:
        if not pr.by_agent:
            found.append(f"opened by {pr.author}, not by the Copilot cloud agent")
        if not pr.has_owner_task:
            found.append(f"no linked issue from the owner labelled {TASK_LABEL}")
        if not pr.agent_finished:
            found.append("the agent has not finished")
        if pr.head not in pr.reviewed_heads:
            found.append("Copilot has not reviewed the latest commit")
        if not main_healthy:
            found.append("main is not healthy")
    if not pr.files:
        found.append("no changed files")
    if touched := [f for f in pr.files if is_protected(f, protected)]:
        found.append(f"changes protected files: {', '.join(touched[:3])}")
    if pr.open_threads:
        found.append("unresolved review comments")
    if pr.changes_requested:
        found.append("changes requested")
    if pr.mergeable != "MERGEABLE":
        found.append(f"mergeable state is {pr.mergeable}")
    if not any(
        c["name"] == REQUIRED_CHECK
        and c["app"] == "github-actions"
        and c["conclusion"] == "success"
        for c in pr.checks
    ):
        found.append(f"{REQUIRED_CHECK} has not passed")
    bad = sorted({c["name"] for c in pr.checks if c["conclusion"] not in GOOD_CONCLUSIONS})
    if bad:
        found.append(f"checks failing or running: {', '.join(bad[:3])}")
    return found


Gh = Callable[..., Any]


def gh(*args: str) -> Any:
    is_read = not set(args) & {"-f", "-X"}
    for _ in range(3 if is_read else 1):
        result = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=60)
        if not result.returncode:
            break
    if result.returncode:
        raise RuntimeError(f"gh api {args[0]}: {result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else None


def changed_files(call: Gh, repo: str, number: int) -> list[str]:
    """List old and new paths. GitHub stops at 3,000 files, so refuse a partial list."""
    path = f"repos/{repo}/pulls/{number}"
    pages = call(f"{path}/files?per_page=100", "--paginate", "--slurp")
    files = [file for page in pages for file in page]
    if len(files) != call(path)["changed_files"]:
        raise RuntimeError(f"#{number}: the list of changed files is incomplete")
    return [p for f in files for p in (f["filename"], f.get("previous_filename")) if p]


def login(actor: dict[str, str] | None) -> str:
    """GraphQL drops the [bot] suffix. Restore it so a user cannot pose as a bot."""
    if not actor:
        return "ghost"
    return actor["login"] + ("[bot]" if actor["__typename"] == "Bot" else "")


def agent_finished(events: list[dict[str, Any]]) -> bool:
    """Copilot code review also logs that it started, but never that it finished. Ignore it."""
    work = [
        e["event"]
        for e in events
        if str(e.get("event", "")).startswith("copilot_work_")
        and (e.get("performed_via_github_app") or {}).get("slug") == AGENT
    ]
    return bool(work) and work[-1] == "copilot_work_finished"


class Conductor:
    def __init__(self, repo: str, app: str, dry_run: bool, call: Gh = gh) -> None:
        self.repo, self.app, self.dry_run, self.call = repo, app, dry_run, call
        self.owner, self.name = repo.split("/")
        self.protected = protected_paths(CODEOWNERS.read_text())
        self.main_run: dict[str, Any] = {}

    def get(self, path: str) -> Any:
        return self.call(f"repos/{self.repo}/{path}")

    def get_all(self, path: str) -> list[Any]:
        pages = self.call(f"repos/{self.repo}/{path}", "--paginate", "--slurp")
        return [item for page in pages for item in page]

    def write(self, *args: str) -> Any:
        if self.dry_run:
            print("  dry run, would call:", args[0], *[a for a in args if a.startswith("title=")])
            return None
        return self.call(*args)

    def mutate(self, name: str, node_id: str) -> None:
        payload = (
            f"mutation($id: ID!) {{ {name}(input: {{pullRequestId: $id}}) {{ clientMutationId }} }}"
        )
        self.write("graphql", "-f", f"query={payload}", "-f", f"id={node_id}")

    def pull_requests(self) -> list[PullRequest]:
        data = self.call(
            "graphql",
            "-f",
            f"query={PULLS_QUERY}",
            "-f",
            f"owner={self.owner}",
            "-f",
            f"name={self.name}",
        )
        candidates = {f"{AGENT}[bot]", f"{self.app}[bot]", self.owner}
        nodes = data["data"]["repository"]["pullRequests"]["nodes"]
        return [self.load(n) for n in nodes if login(n["author"]) in candidates]

    def opened_by_agent(self, number: int, author: str) -> bool:
        """GitHub shows the person who assigned the task as the author of the agent's work.

        It also records the app that opened the pull request, which a person cannot set.
        """
        if author == f"{AGENT}[bot]":
            return True
        app = self.get(f"issues/{number}").get("performed_via_github_app") or {}
        return author == self.owner and app.get("slug") == AGENT

    def load(self, node: dict[str, Any]) -> PullRequest:
        number, head = node["number"], node["headRefOid"]
        author = login(node["author"])
        events = self.get_all(f"issues/{number}/timeline?per_page=100")
        runs = self.get(f"commits/{head}/check-runs?per_page=100&filter=latest")
        if runs["total_count"] > len(runs["check_runs"]):
            raise RuntimeError(f"#{number} has too many check runs to verify")
        resumed = [
            e["created_at"]
            for e in events
            if e.get("event") == "unlabeled" and e["label"]["name"] == HUMAN_LABEL
        ]
        failed = self.get(
            f"actions/workflows/ci.yml/runs?branch={node['headRefName']}&status=failure&per_page=1"
            + (f"&created=>{resumed[-1]}" if resumed else "")
        )
        reviews = node["reviews"]["nodes"]
        latest_state = {
            login(r["author"]): r["state"] for r in reviews if r["state"] != "COMMENTED"
        }
        threads = node["reviewThreads"]
        tasks = {
            i["number"]: {x["name"] for x in i["labels"]["nodes"]}
            for i in node["closingIssuesReferences"]["nodes"]
            if (i["author"] or {}).get("login") == self.owner
        }
        tasks = {number: names for number, names in tasks.items() if TASK_LABEL in names}
        pushed = node["commits"]["nodes"][-1]["commit"]["committedDate"]
        return PullRequest(
            number=number,
            node_id=node["id"],
            author=author,
            by_agent=self.opened_by_agent(number, author),
            base=node["baseRefName"],
            branch=node["headRefName"],
            head=head,
            draft=node["isDraft"],
            from_fork=node["isCrossRepository"],
            mergeable=node["mergeable"],
            labels={x["name"] for x in node["labels"]["nodes"]},
            has_owner_task=bool(tasks),
            files=changed_files(self.call, self.repo, number),
            agent_finished=agent_finished(events),
            reviewed_heads={
                r["commit"]["oid"]
                for r in reviews
                if r["commit"] and login(r["author"]) == f"{REVIEWER}[bot]"
            },
            open_threads=threads["pageInfo"]["hasNextPage"]
            or any(not t["isResolved"] for t in threads["nodes"]),
            changes_requested="CHANGES_REQUESTED" in latest_state.values(),
            failed_runs=failed["total_count"],
            checks=[
                {
                    "name": c["name"],
                    "app": c["app"]["slug"],
                    "conclusion": c["conclusion"] or c["status"],
                }
                for c in runs["check_runs"]
            ],
            closes=set(tasks),
            queued=os.environ.get("TASK_QUEUE") == "on"
            # The agent may have dropped the link to its issue. The queue restores it.
            and (not tasks or any(n.startswith(QUEUE_LABEL) for t in tasks.values() for n in t)),
            database_id=node["databaseId"],
            pushed_at=datetime.fromisoformat(pushed).astimezone(UTC),
        )

    def main_status(self) -> tuple[str, str]:
        runs = self.get("actions/workflows/ci.yml/runs?branch=main&event=push&per_page=1")
        if not runs["workflow_runs"]:
            return "unknown", ""
        run = self.main_run = runs["workflow_runs"][0]
        if run["head_sha"] != self.get("commits/main")["sha"]:
            return "running", run["head_sha"]  # CI for the newest commit has not appeared yet.
        return run["conclusion"] or "running", run["head_sha"]

    def handle_broken_main(self, sha: str) -> None:
        """Run failed checks again. If they fail again, revert the last automatic merge once.

        A test may fail only because a shared machine was slow, which is no reason to revert.
        """
        if self.get(f"issues?labels={BROKEN_LABEL}&state=open&per_page=1"):
            return
        if self.main_run.get("run_attempt", 1) == 1:
            print("main: the failed checks run again before anything is reverted")
            path = f"repos/{self.repo}/actions/runs/{self.main_run['id']}/rerun-failed-jobs"
            self.write(path, "-X", "POST")
            return
        reverted = ""
        for pull in self.get(f"commits/{sha}/pulls"):
            detail = self.get(f"pulls/{pull['number']}")
            if (detail.get("merged_by") or {}).get("login") == f"{self.app}[bot]":
                self.mutate("revertPullRequest", detail["node_id"])
                reverted = f"\n\nA pull request reverting #{pull['number']} has been opened."
                self.reopen_tasks(detail)
        self.write(
            f"repos/{self.repo}/issues",
            "-f",
            f"title=main is broken at {sha[:7]}",
            "-f",
            f"body=CI failed on main at {sha}. Automatic merging is paused until it passes."
            f"{reverted}",
            "-f",
            f"labels[]={BROKEN_LABEL}",
            "-f",
            f"assignees[]={self.owner}",
        )

    def reopen_tasks(self, pull: dict[str, Any]) -> None:
        """What a reverted pull request did is open again, and the tasks after it must wait."""
        for number in re.findall(r"(?i)\b(?:fixes|closes|resolves) #(\d+)", pull["body"] or ""):
            issue = f"repos/{self.repo}/issues/{number}"
            self.write(issue, "-X", "PATCH", "-f", "state=open")
            self.write(f"{issue}/labels", "-f", f"labels[]={HUMAN_LABEL}")
            self.write(
                f"{issue}/comments",
                "-f",
                f"body=#{pull['number']} is reverted, because CI failed twice on main after the "
                f"merge. So this is not done, and its lane waits. @{self.owner}",
            )

    def close_broken_issues(self) -> None:
        for issue in self.get(f"issues?labels={BROKEN_LABEL}&state=open&per_page=10"):
            self.write(
                f"repos/{self.repo}/issues/{issue['number']}", "-X", "PATCH", "-f", "state=closed"
            )

    def ask_for_human(self, pr: PullRequest, reason: str) -> None:
        issue = f"repos/{self.repo}/issues/{pr.number}"
        self.write(f"{issue}/labels", "-f", f"labels[]={HUMAN_LABEL}")
        self.write(
            f"{issue}/comments",
            "-f",
            f"body={reason} Automatic merging has stopped for this pull request. "
            f"Remove the `{HUMAN_LABEL}` label to resume. @{self.owner}",
        )

    def release_waiting_ci(self, pr: PullRequest) -> None:
        """Start CI that GitHub holds back on Copilot's changes, if the workflows are unchanged.

        A changed workflow could give itself write access, so those runs wait for a person.
        """
        if (
            not pr.by_agent
            or pr.base != "main"
            or pr.from_fork
            or not pr.has_owner_task
            or not pr.files
            or any(is_protected(f, self.protected) for f in pr.files)
        ):
            return
        runs = self.get(
            f"actions/workflows/ci.yml/runs?head_sha={pr.head}&status=action_required&per_page=20"
        )["workflow_runs"]
        if not runs:
            return
        # The file list is only right if neither the head nor the base has changed since.
        now = self.get(f"pulls/{pr.number}")
        if now["head"]["sha"] != pr.head or now["base"]["ref"] != "main":
            return
        for run in runs:
            belongs = [p["number"] for p in run["pull_requests"]] == [pr.number]
            if not belongs or run["event"] != "pull_request" or run["run_attempt"] != 1:
                continue
            print(f"#{pr.number}: starting CI")
            try:
                self.write(f"repos/{self.repo}/actions/runs/{run['id']}/rerun", "-X", "POST")
            except RuntimeError as error:
                print(f"::warning::#{pr.number}: approve CI on the pull request. {error}")

    def merge(self, pr: PullRequest) -> None:
        if pr.draft:
            self.mutate("markPullRequestReadyForReview", pr.node_id)
        self.write(
            f"repos/{self.repo}/pulls/{pr.number}/merge",
            "-X",
            "PUT",
            "-f",
            f"sha={pr.head}",
            "-f",
            "merge_method=squash",
        )

    def run(self) -> bool:
        """Do one round. Return whether any pull request may still need the conductor."""
        status, sha = self.main_status()
        print(f"main: {status}")
        if status == "failure":
            self.handle_broken_main(sha)
        elif status == "success":
            self.close_broken_issues()

        pulls = self.pull_requests()
        for pr in pulls:
            self.release_waiting_ci(pr)
        for pr in pulls:
            reasons = blockers(pr, self.protected, self.app, status == "success")
            print(f"#{pr.number}: {'ready' if not reasons else '; '.join(reasons)}")
            if (
                pr.by_agent
                and pr.agent_finished
                and not pr.queued
                and pr.failed_runs >= MAX_FAILED_RUNS
                and HUMAN_LABEL not in pr.labels
                and reasons
            ):
                self.ask_for_human(pr, f"CI has failed {pr.failed_runs} times.")
            if not reasons:
                try:
                    self.merge(pr)
                except RuntimeError as error:
                    # For example an open code scanning alert, which the checks do not show.
                    if "rule violations" not in str(error):
                        raise
                    print(f"::warning::{error}")
                    detail = str(error).split("rule violations found", 1)[-1]
                    self.ask_for_human(pr, f"GitHub refused the merge: {' '.join(detail.split())}")
                    continue
                return True  # Let main's CI finish before the next merge.
        return any(
            HUMAN_LABEL not in pr.labels and (pr.by_agent or pr.author == f"{self.app}[bot]")
            for pr in pulls
        )

    def watch(
        self,
        minutes: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> bool:
        """Repeat until nothing is open for a while. Return whether work was left at the end."""
        idle, deadline = 0, clock() + minutes * 60
        while clock() < deadline:
            try:
                idle = 0 if self.run() else idle + 1
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                print(f"::warning::{error}")
            if idle >= IDLE_ROUNDS:
                return False
            sys.stdout.flush()
            sleep(WATCH_SECONDS)
        return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--watch", type=int, metavar="MINUTES")
    options = parser.parse_args()
    try:
        conductor = Conductor(os.environ["REPO"], os.environ["APP_SLUG"], options.dry_run)
        if options.watch:
            more = conductor.watch(options.watch)
            with open(os.environ["GITHUB_OUTPUT"], "a") as output:
                output.write(f"more={str(more).lower()}\n")
        else:
            conductor.run()
    except RuntimeError as error:
        sys.exit(str(error))
