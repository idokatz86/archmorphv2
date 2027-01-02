import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from merge_conductor import (
    CODEOWNERS,
    Conductor,
    PullRequest,
    agent_finished,
    blockers,
    changed_files,
    is_protected,
    login,
    protected_paths,
)

APP = "archmorph-conductor"
PROTECTED = [".github/", "AGENTS.md", "evals/"]
CI_OK = {"name": "ci-ok", "app": "github-actions", "conclusion": "success"}

GOOD = PullRequest(
    number=7,
    node_id="PR_7",
    author="copilot-swe-agent[bot]",
    by_agent=True,
    base="main",
    branch="copilot/x",
    head="abc",
    draft=True,
    from_fork=False,
    mergeable="MERGEABLE",
    labels=set(),
    has_owner_task=True,
    files=["server/src/archmorph/graph.py"],
    agent_finished=True,
    reviewed_heads={"abc"},
    open_threads=False,
    changes_requested=False,
    failed_runs=0,
    checks=[CI_OK],
)
HELD_RUN = {
    "id": 99,
    "event": "pull_request",
    "run_attempt": 1,
    "pull_requests": [{"number": 7}],
}
REVERT = replace(
    GOOD,
    author=f"{APP}[bot]",
    by_agent=False,
    has_owner_task=False,
    agent_finished=False,
    reviewed_heads=set(),
)


def pull_node(**changes: Any) -> dict[str, Any]:
    empty: dict[str, Any] = {"nodes": []}
    node: dict[str, Any] = {
        "id": "PR_7",
        "databaseId": 700,
        "number": 7,
        "commits": {"nodes": [{"commit": {"committedDate": "2026-12-27T10:00:00Z"}}]},
        "isDraft": True,
        "isCrossRepository": False,
        "baseRefName": "main",
        "headRefName": "copilot/x",
        "headRefOid": "abc",
        "mergeable": "MERGEABLE",
        "author": {"login": "copilot-swe-agent", "__typename": "Bot"},
        "labels": empty,
        "closingIssuesReferences": empty,
        "reviews": empty,
        "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False}},
    }
    return node | changes


def answer(path: str, events: list[dict[str, Any]] | None = None) -> Any:
    if "/timeline" in path:
        return [events or []]
    if "/files" in path:
        return [[]]
    if "check-runs" in path:
        return {"total_count": 0, "check_runs": []}
    return {"changed_files": 0, "total_count": 2}


def test_finished_green_agent_pull_request_is_ready() -> None:
    assert blockers(GOOD, PROTECTED, APP, main_healthy=True) == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"author": "idokatz86", "by_agent": False}, "not by the Copilot cloud agent"),
        ({"from_fork": True}, "same-repository"),
        ({"base": "other"}, "same-repository"),
        ({"has_owner_task": False}, "no linked issue"),
        ({"agent_finished": False}, "not finished"),
        ({"reviewed_heads": {"older"}}, "latest commit"),
        ({"files": ["server/a.py", ".github/workflows/ci.yml"]}, "protected files"),
        ({"files": []}, "no changed files"),
        ({"open_threads": True}, "unresolved"),
        ({"changes_requested": True}, "changes requested"),
        ({"mergeable": "UNKNOWN"}, "mergeable state"),
        ({"labels": {"needs-human"}}, "needs-human"),
        ({"checks": []}, "ci-ok has not passed"),
        ({"checks": [{**CI_OK, "app": "other-app"}]}, "ci-ok has not passed"),
        ({"checks": [CI_OK, {**CI_OK, "name": "scan", "conclusion": "failure"}]}, "scan"),
        ({"checks": [CI_OK, {**CI_OK, "name": "scan", "conclusion": "in_progress"}]}, "scan"),
    ],
)
def test_each_problem_blocks_the_merge(change: dict[str, Any], reason: str) -> None:
    found = blockers(replace(GOOD, **change), PROTECTED, APP, main_healthy=True)
    assert any(reason in item for item in found), found


def test_broken_main_blocks_agents_but_not_the_revert() -> None:
    assert blockers(GOOD, PROTECTED, APP, main_healthy=False) == ["main is not healthy"]
    assert blockers(REVERT, PROTECTED, APP, main_healthy=False) == []
    assert blockers(replace(REVERT, checks=[]), PROTECTED, APP, main_healthy=False)


def test_a_user_cannot_pose_as_a_bot() -> None:
    assert login({"login": "copilot-swe-agent", "__typename": "User"}) == "copilot-swe-agent"
    assert login({"login": "copilot-swe-agent", "__typename": "Bot"}) == GOOD.author


def test_protected_paths_cover_the_rules_and_reject_unsupported_patterns() -> None:
    protected = protected_paths(CODEOWNERS.read_text())
    for file in (
        ".github/workflows/ci.yml",
        ".github/CODEOWNERS",
        "AGENTS.md",
        "scripts/merge_conductor.py",
        "evals/answers/a.json",
        "server/pytest.ini",
    ):
        assert is_protected(file, protected), file
    assert not is_protected("server/src/archmorph/app.py", protected)
    assert not is_protected("docs/AGENTS.md", protected)
    with pytest.raises(ValueError, match="unsupported"):
        protected_paths("*.yml @someone")


def test_changed_files_include_old_names_and_refuse_a_partial_list() -> None:
    def call(path: str, *_: str) -> Any:
        if path.endswith("/pulls/1") or path.endswith("/pulls/2"):
            return {"changed_files": int(path[-1])}
        return [[{"filename": "docs/a.md", "previous_filename": "evals/a.md"}]]

    assert changed_files(call, "o/r", 1) == ["docs/a.md", "evals/a.md"]
    with pytest.raises(RuntimeError, match="incomplete"):
        changed_files(call, "o/r", 2)


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        (["agent started", "agent finished", "reviewer started"], True),
        (["agent started", "reviewer started", "agent finished"], True),
        (["agent started", "agent finished", "agent started"], False),
        (["agent started", "agent finished_failure"], False),
        (["reviewer started"], False),
        ([], False),
    ],
)
def test_only_the_agents_own_events_count(log: list[str], expected: bool) -> None:
    apps = {"agent": "copilot-swe-agent", "reviewer": "copilot-pull-request-reviewer"}
    events: list[dict[str, Any]] = [{"event": "committed"}]
    for who, what in (entry.split() for entry in log):
        app = {"slug": apps[who]}
        events.append({"event": f"copilot_work_{what}", "performed_via_github_app": app})
    assert agent_finished(events) is expected


class FakeGitHub:
    def __init__(self, main: str, broken_issues: list[Any] | None = None) -> None:
        self.main, self.broken_issues, self.writes = main, broken_issues or [], []
        self.waiting: list[Any] = []
        self.head, self.base = GOOD.head, "main"
        self.refuse_rerun = False
        self.refuse_merge = ""
        self.newest = "badc0de123"
        self.attempt = 2

    def __call__(self, path: str, *args: str) -> Any:
        if "runs?branch=main" in path:
            run = {"conclusion": self.main, "head_sha": "badc0de123", "id": 77}
            run["run_attempt"] = self.attempt
            return {"workflow_runs": [run]}
        if path.endswith("/commits/main"):
            return {"sha": self.newest}
        if "status=action_required" in path:
            return {"workflow_runs": self.waiting}
        if path.endswith(("/pulls/7", "/pulls/8")):
            return {"head": {"sha": self.head}, "base": {"ref": self.base}}
        if path.endswith("/pulls"):
            return [{"number": 5}]
        if path.endswith("/pulls/5"):
            merged = {"login": f"{APP}[bot]"}
            return {"node_id": "PR_5", "merged_by": merged}
        if "issues?labels=main-broken" in path:
            return self.broken_issues
        self.writes.append((path, *args))
        if self.refuse_rerun and path.endswith(("/rerun", "/rerun-failed-jobs")):
            raise RuntimeError("refused")
        if self.refuse_merge and path.endswith("/pulls/7/merge"):
            raise RuntimeError(self.refuse_merge)
        return None


def conduct(github: FakeGitHub, *prs: PullRequest, dry_run: bool = False) -> str:
    conductor = Conductor("idokatz86/archmorphv2", APP, dry_run, github)
    conductor.pull_requests = lambda: list(prs)  # type: ignore[method-assign]
    conductor.run()
    return "\n".join(" ".join(call) for call in github.writes)


def test_merges_one_pull_request_at_the_checked_commit() -> None:
    writes = conduct(FakeGitHub("success"), GOOD, replace(GOOD, number=8))
    assert "markPullRequestReadyForReview" in writes
    assert "pulls/7/merge -X PUT -f sha=abc" in writes
    assert "pulls/8" not in writes


def test_watch_stops_when_nothing_is_open_and_survives_a_failed_read() -> None:
    conductor = Conductor("idokatz86/archmorphv2", APP, False, FakeGitHub("success"))
    rounds: list[Any] = [True, RuntimeError("dropped connection"), *[False] * 6, True]
    now = 0.0

    def pass_time(seconds: float) -> None:
        nonlocal now
        now += seconds

    def run() -> bool:
        result = rounds.pop(0)
        if isinstance(result, Exception):
            raise result
        return bool(result)

    conductor.run = run  # type: ignore[method-assign]
    assert conductor.watch(50, clock=lambda: now, sleep=pass_time) is False
    assert rounds == [True]

    def slow_run() -> bool:
        pass_time(100)
        return True

    conductor.run, now = slow_run, 0.0  # type: ignore[method-assign]
    assert conductor.watch(10, clock=lambda: now, sleep=pass_time) is True
    assert now <= 10 * 60 + 100 + 75


def test_pull_requests_waiting_for_a_person_do_not_keep_the_watch_alive() -> None:
    conductor = Conductor("idokatz86/archmorphv2", APP, False, FakeGitHub("success"))
    waiting = replace(GOOD, labels={"needs-human"})
    conductor.pull_requests = lambda: [waiting]  # type: ignore[method-assign]
    assert conductor.run() is False
    conductor.pull_requests = lambda: [replace(GOOD, checks=[])]  # type: ignore[method-assign]
    assert conductor.run() is True


def test_an_older_green_run_does_not_make_main_healthy() -> None:
    github = FakeGitHub("success")
    github.newest = "newer"
    assert "/merge" not in conduct(github, GOOD)


def test_dry_run_writes_nothing() -> None:
    assert conduct(FakeGitHub("success"), GOOD, dry_run=True) == ""
    assert conduct(FakeGitHub("failure"), GOOD, dry_run=True) == ""


def test_broken_main_is_reverted_and_reported_once() -> None:
    writes = conduct(FakeGitHub("failure"), GOOD)
    assert "revertPullRequest" in writes
    assert "id=PR_5" in writes
    assert "title=main is broken at badc0de" in writes
    assert "/merge" not in writes
    assert "open the task of that pull request again" in writes
    assert conduct(FakeGitHub("failure", [{"number": 9}]), GOOD) == ""


def test_a_check_that_fails_once_on_main_runs_again_before_a_revert() -> None:
    # An open alert about an earlier commit does not stop the second try.
    github = FakeGitHub("failure", [{"number": 9}])
    github.attempt = 1
    writes = conduct(github, GOOD)
    assert "actions/runs/77/rerun-failed-jobs -X POST" in writes
    assert "revertPullRequest" not in writes
    assert "main is broken" not in writes
    assert "/merge" not in writes


def test_when_the_checks_cannot_run_again_the_owner_still_hears_of_it() -> None:
    github = FakeGitHub("failure")
    github.attempt, github.refuse_rerun = 1, True
    writes = conduct(github, GOOD)
    assert "revertPullRequest" in writes
    assert "main is broken at badc0de" in writes


def test_repeated_failures_ask_for_a_person() -> None:
    stuck = replace(GOOD, failed_runs=3, checks=[{**CI_OK, "conclusion": "failure"}])
    writes = conduct(FakeGitHub("success"), stuck)
    assert "issues/7/labels" in writes
    assert "/merge" not in writes


def test_a_merge_refused_by_a_rule_asks_for_a_person_and_does_not_block_others() -> None:
    github = FakeGitHub("success")
    github.refuse_merge = "gh: Repository rule violations found\n\nCodeQL has detected 1 alert\n"
    writes = conduct(github, GOOD, replace(GOOD, number=8))
    assert "issues/7/labels" in writes
    assert "GitHub refused the merge: CodeQL has detected 1 alert" in writes
    assert "pulls/8/merge" in writes


def test_another_merge_error_is_tried_again_later() -> None:
    github = FakeGitHub("success")
    github.refuse_merge = "HTTP 502"
    with pytest.raises(RuntimeError, match="502"):
        conduct(github, GOOD)
    assert not any("labels" in " ".join(call) for call in github.writes)


@pytest.mark.parametrize(("switch", "queued"), [("on", True), ("off", False), ("", False)])
def test_a_pull_request_counts_as_queued_only_while_the_queue_runs(
    monkeypatch: pytest.MonkeyPatch, switch: str, queued: bool
) -> None:
    monkeypatch.setenv("TASK_QUEUE", switch)
    labels = {"nodes": [{"name": "autopilot"}, {"name": "lane:web"}]}
    task = {"number": 5, "author": {"login": "idokatz86"}, "labels": labels}
    node = pull_node(closingIssuesReferences={"nodes": [task]})
    loaded = Conductor("idokatz86/archmorphv2", APP, True, lambda path, *_: answer(path)).load(node)
    assert loaded.queued is queued
    unlinked = Conductor("idokatz86/archmorphv2", APP, True, lambda path, *_: answer(path))
    assert unlinked.load(pull_node()).queued is queued
    assert loaded.closes == {5}


def test_failed_runs_do_not_stop_an_agent_that_is_still_working() -> None:
    working = replace(GOOD, failed_runs=9, agent_finished=False)
    assert "needs-human" not in conduct(FakeGitHub("success"), working)


def test_the_task_queue_has_its_own_limit_for_failed_runs() -> None:
    stuck = replace(GOOD, failed_runs=9, checks=[{**CI_OK, "conclusion": "failure"}], queued=True)
    assert "needs-human" not in conduct(FakeGitHub("success"), stuck)


def test_failures_are_counted_from_the_last_time_a_person_resumed() -> None:
    label = {"name": "needs-human"}
    events = [
        {"event": "labeled", "label": label, "created_at": "2026-12-27T10:00:00Z"},
        {"event": "unlabeled", "label": label, "created_at": "2026-12-27T11:00:00Z"},
        {"event": "unlabeled", "label": {"name": "other"}, "created_at": "2026-12-27T12:00:00Z"},
    ]
    asked: list[str] = []

    def call(path: str, *_: str) -> Any:
        asked.append(path)
        return answer(path, events)

    node = pull_node()
    assert Conductor("idokatz86/archmorphv2", APP, True, call).load(node).failed_runs == 2
    failures = next(path for path in asked if "status=failure" in path)
    assert failures.endswith("&created=>2026-12-27T11:00:00Z")


@pytest.mark.parametrize(
    ("change", "head", "run", "started"),
    [
        ({}, "abc", {}, True),
        ({"files": [".github/workflows/ci.yml"]}, "abc", {}, False),
        ({"has_owner_task": False}, "abc", {}, False),
        ({"base": "other"}, "abc", {}, False),
        ({"from_fork": True}, "abc", {}, False),
        ({}, "moved", {}, False),
        ({}, "abc", {"run_attempt": 2}, False),
        ({}, "abc", {"pull_requests": [{"number": 7}, {"number": 8}]}, False),
    ],
)
def test_held_ci_starts_only_when_the_workflows_are_unchanged(
    change: dict[str, Any], head: str, run: dict[str, Any], started: bool
) -> None:
    github = FakeGitHub("success")
    github.head = head
    github.waiting = [{**HELD_RUN, **run}]
    writes = conduct(github, replace(GOOD, checks=[], **change))
    assert ("actions/runs/99/rerun" in writes) is started


def test_held_ci_does_not_start_after_a_retarget() -> None:
    github = FakeGitHub("success")
    github.waiting, github.base = [HELD_RUN], "other"
    assert "rerun" not in conduct(github, replace(GOOD, checks=[]))


def test_a_refused_start_does_not_stop_other_merges() -> None:
    github = FakeGitHub("success")
    github.waiting, github.refuse_rerun = [HELD_RUN], True
    writes = conduct(github, replace(GOOD, checks=[]), replace(GOOD, number=8))
    assert "actions/runs/99/rerun" in writes
    assert "pulls/8/merge" in writes


@pytest.mark.parametrize(
    ("author", "app", "expected"),
    [
        ("copilot-swe-agent[bot]", None, True),
        ("idokatz86", {"slug": "copilot-swe-agent"}, True),
        ("idokatz86", None, False),
        ("idokatz86", {"slug": "another-app"}, False),
        ("stranger", {"slug": "copilot-swe-agent"}, False),
        ("copilot-swe-agent", None, False),
    ],
)
def test_who_opened_the_pull_request(author: str, app: Any, expected: bool) -> None:
    issue = {"performed_via_github_app": app}
    conductor = Conductor("idokatz86/archmorphv2", APP, True, lambda *_: issue)
    assert conductor.opened_by_agent(7, author) is expected


def test_details_are_not_loaded_for_strangers() -> None:
    authors = [
        ("copilot-swe-agent", "Bot"),
        ("copilot-swe-agent", "User"),
        (APP, "Bot"),
        ("idokatz86", "User"),
    ]
    nodes = [
        {"number": i, "author": {"login": name, "__typename": kind}}
        for i, (name, kind) in enumerate(authors)
    ]
    data = {"data": {"repository": {"pullRequests": {"nodes": nodes}}}}
    conductor = Conductor("idokatz86/archmorphv2", APP, True, lambda *_: data)
    conductor.load = lambda node: node["number"]  # type: ignore[method-assign, assignment]
    assert conductor.pull_requests() == [0, 2, 3]
