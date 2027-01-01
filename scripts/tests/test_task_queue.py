import json
import re
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import task_queue
from task_queue import BOT, MAX_STARTS, STARTS_PER_DAY, TaskQueue, may_resolve
from test_merge_conductor import APP, CI_OK, GOOD

from merge_conductor import Conductor

NOW = datetime(2026, 12, 29, 3, 0, tzinfo=UTC)
OLD = NOW - timedelta(hours=2)
PR = replace(GOOD, closes={5}, queued=True, database_id=700, pushed_at=OLD)


def issue(
    number: int = 5, lane: str = "server", user: str = "owner", **changes: Any
) -> dict:
    labels = [
        {"name": n} for n in ("autopilot", f"lane:{lane}", *changes.pop("labels", ()))
    ]
    body = changes.pop("body", "**Agent:** `bug-master`\n\nFix it.")
    return {
        "number": number,
        "title": "Fix",
        "body": body,
        "labels": labels,
        "user": {"login": user},
        **changes,
    }


def note(task: str, at: datetime = OLD, user: str = BOT) -> dict:
    body = f"Started. <!-- task-queue {task} -->"
    return {
        "id": 1,
        "body": body,
        "created_at": at.isoformat(),
        "user": {"login": user},
    }


def task(state: str = "completed", identifier: str = "t1") -> dict:
    return {
        "id": identifier,
        "state": state,
        "created_at": OLD.isoformat(),
        "updated_at": OLD.isoformat(),
        "custom_agent": {"id": "bug-master"},
        "artifacts": [{"type": "pull", "data": {"id": 700}}],
    }


class World:
    """A small stand-in for GitHub that records what the queue changes."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, **state: Any) -> None:
        self.issues = state.get("issues", [issue()])
        self.notes = state.get("notes", [])
        self.pulls = state.get("pulls", [])
        self.tasks = state.get("tasks", [])
        self.threads = state.get("threads", [])
        self.events = state.get("events", [])
        self.refuse = state.get("refuse", "")
        self.writes: list[tuple[str, ...]] = []
        self.started: list[dict] = []
        conductor = Conductor("owner/repo", APP, state.get("dry_run", False), self.gh)
        monkeypatch.setattr(conductor, "pull_requests", lambda: self.pulls)
        monkeypatch.setattr(
            conductor, "main_status", lambda: (state.get("main", "success"), "x")
        )
        self.queue = TaskQueue(conductor, self.agents, lambda: NOW)

    def gh(self, path: str, *args: str) -> Any:
        if path == "graphql" and "reviewThreads" in args[1]:
            threads = {"reviewThreads": {"nodes": self.threads}}
            return {"data": {"repository": {"pullRequest": threads}}}
        if "-f" in args or "-X" in args:
            self.writes.append((path, *args))
            if path.endswith("/issues/5/comments") and "task-queue" in str(args):
                self.notes.append(note("pending", NOW))
            return {"id": 1}
        if "timeline" in path:
            return [self.events]
        if "/comments" in path:
            return [self.notes if "/5/" in path or "since=" in path else []]
        if "labels=autopilot-status" in path:
            return []
        if "issues?labels=autopilot" in path:
            return [self.issues]
        return {"body": "Text"}

    def agents(self, method: str, path: str, payload: dict | None = None) -> Any:
        if method == "GET":
            return {"tasks": self.tasks}
        if self.refuse:
            raise RuntimeError(self.refuse)
        self.started.append(payload or {})
        return {"id": "new", "html_url": "https://example.com"}

    def run(self) -> str:
        self.queue.run()
        return "\n".join(str(w) for w in self.writes)


def thread(**changes: Any) -> dict:
    def comment(author: str, kind: str = "Bot") -> dict:
        actor = {"login": author, "__typename": kind}
        return {"author": actor, "originalCommit": {"oid": "older"}}

    comments = [comment("copilot-pull-request-reviewer")]
    comments += [comment(*c) for c in changes.pop("replies", [("copilot-swe-agent",)])]
    base = {"id": "T", "isResolved": False, "isOutdated": False}
    return base | {"comments": {"nodes": comments}} | changes


def test_starts_the_lowest_issue_of_each_lane_with_its_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    web = issue(3, "web", body="**Agent:** `fe-master`\n\nDraw it.")
    world = World(monkeypatch, issues=[issue(9), issue(5), web])
    world.run()
    assert [s["custom_agent"] for s in world.started] == ["bug-master", "fe-master"]
    assert all(
        s["create_pull_request"] and s["base_ref"] == "main" for s in world.started
    )
    assert (
        "issue #5" in world.started[0]["prompt"]
        and "Fix it." in world.started[0]["prompt"]
    )


@pytest.mark.parametrize(
    "state",
    [
        {"issues": [issue(user="stranger")]},
        {"issues": [issue(labels=["needs-human"])]},
        {"issues": [issue(pull_request={})]},
        {"issues": [issue(body="**Agent:** `../../evil`")]},
        {"issues": [issue(body="No agent")]},
        {"main": "failure"},
        {"main": "running"},
        {"notes": [note("t1")], "tasks": [task("in_progress")]},
        {"notes": [note("pending", NOW)], "tasks": []},
        {"notes": [note("x")] * STARTS_PER_DAY},
        {"dry_run": True},
    ],
)
def test_does_not_start(monkeypatch: pytest.MonkeyPatch, state: dict) -> None:
    world = World(monkeypatch, **state)
    world.run()
    assert not world.started


def test_notes_from_strangers_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    fakes = [note("x", user="stranger")] * STARTS_PER_DAY
    world = World(monkeypatch, notes=fakes)
    world.run()
    assert len(world.started) == 1


def test_the_start_is_written_down_before_it_happens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(monkeypatch, refuse="agent tasks: timed out")
    world.run()
    assert "task-queue pending" in str(world.writes[0])
    assert "task-queue failed" not in str(world.writes)
    world.refuse = ""
    world.run()
    assert not world.started, "the first request may have started a session"


def test_a_refused_start_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(monkeypatch, refuse="agent tasks: 422 no")
    assert "task-queue failed" in world.run()


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"checks": [CI_OK, {**CI_OK, "name": "web", "conclusion": "failure"}]}, "web"),
        ({"mergeable": "CONFLICTING"}, "conflicts"),
        ({"files": [".github/workflows/ci.yml"]}, "Protected files"),
        ({"agent_finished": False}, "ended before"),
        ({"checks": [], "reviewed_heads": set()}, "90 minutes"),
    ],
)
def test_sends_the_agent_back_to_the_same_branch(
    monkeypatch: pytest.MonkeyPatch, changes: dict, expected: str
) -> None:
    world = World(
        monkeypatch, notes=[note("t1")], tasks=[task()], pulls=[replace(PR, **changes)]
    )
    world.run()
    assert [s["head_ref"] for s in world.started] == ["copilot/x"]
    assert "create_pull_request" not in world.started[0]
    assert expected in world.started[0]["prompt"]


def test_a_task_that_needs_protected_files_keeps_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = "**Agent:** `bug-master`\n\nFix it. This changes protected files."
    asked = [issue(body=body)]
    touched = replace(PR, files=["evals/new.json"])
    state: dict[str, Any] = {"issues": asked, "notes": [note("t1")], "tasks": [task()]}

    broken = World(
        monkeypatch, **state, pulls=[replace(touched, mergeable="CONFLICTING")]
    )
    broken.run()
    prompt = broken.started[0]["prompt"]
    assert "keep them" in prompt
    assert "Undo" not in prompt and "Protected files were changed" not in prompt

    ready = World(monkeypatch, **state, pulls=[touched])
    assert "needs you" in ready.run()
    assert not ready.started
    assert "needs-human" in str(ready.writes)

    # CI does not start by itself here, but the review is worth waiting for.
    early = replace(touched, checks=[], reviewed_heads=set(), pushed_at=NOW)
    waits = World(monkeypatch, **state, pulls=[early])
    assert "not reviewed" in waits.run()
    assert "needs-human" not in str(waits.writes)


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"labels": {"needs-human"}, "mergeable": "CONFLICTING"},
        {"checks": [{**CI_OK, "conclusion": "in_progress"}], "pushed_at": NOW},
        {"reviewed_heads": set(), "pushed_at": NOW},
    ],
)
def test_leaves_a_pull_request_alone(
    monkeypatch: pytest.MonkeyPatch, changes: dict
) -> None:
    world = World(
        monkeypatch, notes=[note("t1")], tasks=[task()], pulls=[replace(PR, **changes)]
    )
    world.run()
    assert not world.started


@pytest.mark.parametrize(
    "artifact",
    [
        {"type": "branch", "data": {"head_ref": "copilot/x"}},
        {"type": "pull", "data": {"id": 700}},
    ],
)
def test_waits_for_another_session_on_the_same_branch(
    monkeypatch: pytest.MonkeyPatch, artifact: dict
) -> None:
    other = task("in_progress", "other")
    other["artifacts"] = [artifact]
    broken = replace(PR, mergeable="CONFLICTING")
    world = World(
        monkeypatch, notes=[note("t1")], tasks=[task(), other], pulls=[broken]
    )
    world.run()
    assert not world.started


def test_a_begun_issue_is_finished_before_an_older_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    working = {"notes": [note("t1")], "tasks": [task("in_progress")]}
    world = World(monkeypatch, issues=[issue(3), issue(5)], **working)
    world.run()
    assert not world.started

    linked = replace(PR, mergeable="CONFLICTING")
    world = World(monkeypatch, issues=[issue(3), issue(5)], pulls=[linked])
    world.run()
    assert [s["head_ref"] for s in world.started] == ["copilot/x"]


@pytest.mark.parametrize("state", ["failed", "timed_out", "cancelled"])
def test_a_session_that_broke_off_is_continued(
    monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    world = World(monkeypatch, notes=[note("t1")], tasks=[task(state)], pulls=[PR])
    world.run()
    assert "ended before" in world.started[0]["prompt"]


@pytest.mark.parametrize(
    "changes", [{"mergeable": "CONFLICTING"}, {"files": ["infra/app.bicep"]}]
)
def test_does_not_wait_for_checks_that_never_start(
    monkeypatch: pytest.MonkeyPatch, changes: dict
) -> None:
    fresh = replace(PR, checks=[], reviewed_heads=set(), pushed_at=NOW, **changes)
    world = World(monkeypatch, notes=[note("t1")], tasks=[task()], pulls=[fresh])
    world.run()
    assert [s["head_ref"] for s in world.started] == ["copilot/x"]


def test_two_lanes_never_start_twice_on_one_issue_or_branch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(monkeypatch, issues=[issue(labels=["lane:web"])])
    world.run()
    assert len(world.started) == 1

    broken = replace(PR, mergeable="CONFLICTING", closes={5, 6})
    world = World(monkeypatch, issues=[issue(5), issue(6, "web")], pulls=[broken])
    world.run()
    assert len(world.started) == 1


def test_stops_after_the_last_round_until_a_person_resumes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broken = replace(PR, mergeable="CONFLICTING")
    state = {"notes": [note("t1")] * MAX_STARTS, "tasks": [task()], "pulls": [broken]}
    world = World(monkeypatch, **state)
    assert "labels[]=needs-human" in world.run()
    assert not world.started

    resumed = {
        "event": "unlabeled",
        "label": {"name": "needs-human"},
        "created_at": NOW.isoformat(),
    }
    world = World(monkeypatch, **state, events=[resumed])
    world.run()
    assert len(world.started) == 1


def test_links_the_pull_request_to_its_issue(monkeypatch: pytest.MonkeyPatch) -> None:
    unlinked = replace(PR, closes=set())
    world = World(monkeypatch, notes=[note("t1")], tasks=[task()], pulls=[unlinked])
    assert "Fixes #5" in world.run()


@pytest.mark.parametrize(
    ("changes", "settled"),
    [
        ({}, True),
        ({"replies": [], "isOutdated": True}, True),
        ({"replies": []}, False),
        ({"replies": [("copilot-swe-agent",), ("owner", "User")]}, False),
        ({"replies": [("copilot-swe-agent", "User")]}, False),
        ({"isResolved": True}, False),
        (
            {"replies": [("copilot-swe-agent",), ("copilot-pull-request-reviewer",)]},
            False,
        ),
        ({"replies": [("copilot-swe-agent",)] * 99}, False),
    ],
)
def test_which_comments_are_settled(changes: dict, settled: bool) -> None:
    assert may_resolve(thread(**changes), "abc") is settled
    assert not may_resolve(thread(**changes), "older"), (
        "nobody has reviewed a newer commit"
    )


def test_settled_comments_are_closed_and_open_ones_go_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = {
        "notes": [note("t1")],
        "tasks": [task()],
        "pulls": [replace(PR, open_threads=True)],
    }
    world = World(monkeypatch, **state, threads=[thread()])
    assert "resolveReviewThread" in world.run()
    assert not world.started

    state["pulls"] = [replace(PR, open_threads=True)]
    world = World(monkeypatch, **state, threads=[thread(replies=[])])
    assert "resolveReviewThread" not in world.run()
    assert "Review comments are open" in world.started[0]["prompt"]


def test_a_refused_token_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(monkeypatch)

    def refused(*_: Any) -> Any:
        raise RuntimeError("agent tasks: 401")

    world.queue.agents = refused
    with pytest.raises(RuntimeError, match="401"):
        world.run()
    assert "The queue has stopped" in str(world.writes)


def test_the_token_is_sent_only_to_the_tasks_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = Path(task_queue.__file__).read_text()
    assert len(re.findall("AGENT_TASKS_TOKEN", source)) == 1
    seen = []

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_: Any) -> None: ...

        def read(self, *_: Any) -> bytes:
            return json.dumps({"id": "t"}).encode()

    monkeypatch.setenv("REPO", "owner/repo")
    monkeypatch.setenv("AGENT_TASKS_TOKEN", "secret")
    monkeypatch.setattr(
        task_queue.urllib.request,
        "urlopen",
        lambda r, timeout: seen.append(r) or Response(),
    )
    assert task_queue.agents_api("POST", "tasks", {"prompt": "x"}) == {"id": "t"}
    assert seen[0].full_url == "https://api.github.com/agents/repos/owner/repo/tasks"
