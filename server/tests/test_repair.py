import random
from time import perf_counter
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_promises import APPROVAL, _needs_oracle, _oracle, keeps, link, one, part, reach

from archmorph import repair as repair_module
from archmorph.app import create_app
from archmorph.graph import Graph
from archmorph.repair import RepairRequest

Json = dict[str, Any]


def repair(graph: Json, promises: list[Json], promise_id: str = "p") -> Json:
    response = TestClient(create_app()).post(
        "/api/promises/repair",
        json={"graph": graph, "promises": promises, "promise_id": promise_id},
    )
    assert response.status_code == 200, response.text
    body: Json = response.json()
    return body


def test_still_reaches() -> None:
    graph = {
        "nodes": [part("agent"), part("ok", APPROVAL, "other"), part("db"), part("far")],
        "connections": [
            link("agent", "ok", "sends_to"),
            link("ok", "db", "sends_to"),
            link("db", "far", "unknown", "maybe"),
        ],
    }
    promise = reach("still_reaches", ["agent"], ["db"])
    assert one(graph, promise)["answer"] == "holds"
    answer = one(graph, reach("still_reaches", ["agent"], ["db", "far"]))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["link_id"] == "maybe"
    assert one(graph, reach("still_reaches", ["db"], ["agent"]))["answer"] == "broken"


def test_an_approval_repairs_a_way_around_it() -> None:
    graph = {
        "nodes": [part("agent"), part("mail")],
        "connections": [link("agent", "mail", "sends_to")],
    }
    graph["nodes"][0]["name"] = "Support agent"
    promises = [
        {"id": "p", **reach("only_with_approval", ["agent"], ["mail"])},
        {"id": "work", **reach("still_reaches", ["agent"], ["mail"])},
    ]
    result = repair(graph, promises)
    (first,) = result["repairs"]
    assert first["changes"] == [{"type": "approval", "link_id": "agent>mail"}]
    assert first["action"] == "Put an approval by a person between Support agent and mail."
    assert first["cost"] == "Then a person must approve each request from Support agent to mail."
    assert [a["answer"] for a in first["answers"]] == ["holds", "holds"]
    added = [n for n in first["graph"]["nodes"] if n["id"] not in {"agent", "mail"}]
    assert [n["evidence"]["status"] for n in added] == ["proposed"]
    assert all(
        c["evidence"]["status"] == c["kind_status"] == "proposed"
        for c in first["graph"]["connections"]
    )
    # Nothing that was read is changed: the read parts are as they were.
    assert [(n["id"], n["evidence"]) for n in first["graph"]["nodes"][:2]] == [
        (n["id"], n["evidence"]) for n in graph["nodes"]
    ]
    assert result["complete"] is True


def test_removing_a_link_and_a_refused_repair() -> None:
    graph = {
        "nodes": [part("agent"), part("mail"), part("db")],
        "connections": [link("agent", "mail", "sends_to"), link("agent", "db", "sends_to")],
    }
    graph["nodes"][0]["name"] = "Support agent"
    graph["nodes"][1]["name"] = "Email"
    promises = [{"id": "p", **reach("never_reaches", ["agent"], ["mail"])}]
    result = repair(graph, promises)
    (only,) = result["repairs"]
    assert only["changes"] == [{"type": "remove_link", "link_id": "agent>mail"}]
    assert only["cost"] == "Then Support agent no longer talks to Email directly."

    # The agent must still reach the mail, so the only repair is refused.
    promises.append({"id": "work", **reach("still_reaches", ["agent"], ["mail"])})
    result = repair(graph, promises)
    assert result["repairs"] == []
    assert result["complete"] is True
    assert result["tried"] > 0
    note = result["note"]
    assert f"among {result['tried']} of {result['combinations']}" in note
    assert "may still work" in note
    assert "contradict" not in note and "no repair exists" not in note.lower()


def test_the_cost_of_removing_a_link_names_only_that_link() -> None:
    graph = {
        "nodes": [part("agent"), part("mail")],
        "connections": [
            link("agent", "mail", "sends_to", "first"),
            link("agent", "mail", "needs", "second"),
        ],
    }
    promises = [{"id": "p", **reach("never_reaches", ["agent"], ["mail"])}]
    (both,) = repair(graph, promises)["repairs"]
    assert [c["link_id"] for c in both["changes"]] == ["first", "second"]
    assert both["cost"] == "Then agent no longer talks to mail directly."
    costs = {
        c.change.link_id: c.cost
        for c in repair_module._candidates(Graph.model_validate(graph))
        if c.change.type == "remove_link"
    }
    assert costs["first"] == "Then agent talks to mail directly over 1 link only."


def test_a_second_zone_keeps_a_part_working() -> None:
    graph = {
        "nodes": [
            part("app", zones=["us-east-1a"], region="us-east-1"),
            part("db", zones=["us-east-1a", "us-east-1b"], region="us-east-1"),
            part("west", zones=["us-west-2a"], region="us-west-2"),
        ],
        "connections": [link("app", "db")],
    }
    result = repair(graph, [{"id": "p", **keeps(["app"], "zone", "us-east-1a")}])
    changes = [r["changes"] for r in result["repairs"]]
    assert changes[0] == [{"type": "second_zone", "node_id": "app", "zone": "us-east-1b"}]
    # A zone of another region is never offered.
    assert all(c.get("zone") != "us-west-2a" for group in changes for c in group)
    app = next(n for n in result["repairs"][0]["graph"]["nodes"] if n["id"] == "app")
    assert app["zones"] == ["us-east-1a", "us-east-1b"]
    assert result["repairs"][0]["action"] == "Give app a second zone, us-east-1b."


def test_a_second_zone_for_a_zone_given_as_location() -> None:
    graph = {
        "nodes": [
            part("app", region="us-east-1a"),
            part("db", zones=["US-EAST-1A", "US-EAST-1B"], region="us-east-1"),
        ],
        "connections": [link("app", "db")],
    }
    result = repair(graph, [{"id": "p", **keeps(["app"], "zone", "us-east-1a")}])
    first = result["repairs"][0]
    assert first["changes"] == [{"type": "second_zone", "node_id": "app", "zone": "us-east-1b"}]
    app = next(n for n in first["graph"]["nodes"] if n["id"] == "app")
    assert app["zones"] == ["us-east-1a", "us-east-1b"]
    assert [a["answer"] for a in first["answers"]] == ["holds"]


def test_a_second_zone_stays_within_the_zone_limit() -> None:
    same = ["us-east-1a", *(["US-EAST-1A "] * 9)]
    graph = {
        "nodes": [
            part("app", zones=same, region="us-east-1"),
            part("db", zones=["us-east-1a", "us-east-1b"], region="us-east-1"),
        ],
        "connections": [link("app", "db")],
    }
    result = repair(graph, [{"id": "p", **keeps(["app"], "zone", "us-east-1a")}])
    first = result["repairs"][0]
    assert first["changes"] == [{"type": "second_zone", "node_id": "app", "zone": "us-east-1b"}]
    app = next(n for n in first["graph"]["nodes"] if n["id"] == "app")
    assert app["zones"] == ["us-east-1a", "us-east-1b"]
    Graph.model_validate(first["graph"])


def test_a_new_part_keeps_the_cloud_of_the_part_before_it() -> None:
    graph = {
        "nodes": [
            part("agent", "azurerm_linux_web_app", "azure", region="westeurope", zones=["1"]),
            part("mail", "azurerm_linux_web_app", "azure", region="westeurope", zones=["1"]),
        ],
        "connections": [link("agent", "mail", "sends_to")],
    }
    result = repair(graph, [{"id": "p", **reach("only_with_approval", ["agent"], ["mail"])}])
    first = result["repairs"][0]
    assert first["changes"] == [{"type": "approval", "link_id": "agent>mail"}]
    (added,) = [n for n in first["graph"]["nodes"] if n["id"] not in {"agent", "mail"}]
    assert (added["provider"], added["region"], added["zones"]) == ("azure", "westeurope", ["1"])


def test_a_repair_larger_than_a_design_may_be_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("archmorph.graph.MAX_NODES", 2)
    graph = {"nodes": [part("a"), part("b")], "connections": [link("a", "b", "sends_to")]}
    result = repair(graph, [{"id": "p", **reach("only_with_approval", ["a"], ["b"])}])
    assert [r["changes"] for r in result["repairs"]] == [
        [{"type": "remove_link", "link_id": "a>b"}]
    ]


def test_two_changes_that_only_work_together_and_order() -> None:
    graph = {
        "nodes": [part(n) for n in ("a", "b", "c", "d")],
        "connections": [
            link("a", "b", "sends_to"),
            link("b", "d", "sends_to"),
            link("a", "c", "sends_to"),
            link("c", "d", "sends_to"),
        ],
    }
    promises = [
        {"id": "p", **reach("never_reaches", ["a"], ["d"])},
        {"id": "b", **reach("still_reaches", ["a"], ["b", "c"])},
    ]
    result = repair(graph, promises)
    assert len(result["repairs"]) == 1
    (both,) = result["repairs"]
    assert [c["link_id"] for c in both["changes"]] == ["b>d", "c>d"]
    assert both["action"] == "Remove the link from b to d, and remove the link from c to d."
    assert both["cost"] == (
        "Then b no longer talks to d directly, and c no longer talks to d directly."
    )
    assert result["complete"] is True


def test_a_repair_that_contains_another_is_left_out() -> None:
    graph = {
        "nodes": [part(n) for n in ("a", "b", "d")],
        "connections": [link("a", "b", "sends_to"), link("b", "d", "sends_to")],
    }
    result = repair(graph, [{"id": "p", **reach("never_reaches", ["a"], ["d"])}])
    assert [r["changes"] for r in result["repairs"]] == [
        [{"type": "remove_link", "link_id": "a>b"}],
        [{"type": "remove_link", "link_id": "b>d"}],
    ]
    assert result["note"].startswith(f"Checked {result['tried']} of")


def test_a_gateway_that_changes_nothing_is_not_offered() -> None:
    graph = {"nodes": [part("a"), part("b")], "connections": [link("a", "b", "sends_to")]}
    result = repair(graph, [{"id": "p", **reach("never_reaches", ["a"], ["b"])}])
    assert all(c["type"] != "gateway" for r in result["repairs"] for c in r["changes"])
    assert [r["changes"] for r in result["repairs"]] == [
        [{"type": "remove_link", "link_id": "a>b"}]
    ]


@pytest.mark.parametrize(
    ("promise_id", "message"),
    [("ghost", "No promise has the ID ghost"), ("fine", "is not broken")],
)
def test_clear_errors(promise_id: str, message: str) -> None:
    graph = {"nodes": [part("a"), part("b")], "connections": []}
    response = TestClient(create_app()).post(
        "/api/promises/repair",
        json={
            "graph": graph,
            "promises": [{"id": "fine", **reach("never_reaches", ["a"], ["b"])}],
            "promise_id": promise_id,
        },
    )
    assert response.status_code == 422
    assert message in response.text


def test_time_limit_is_honest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repair_module, "MAX_SECONDS", 0.0)
    graph = {"nodes": [part("a"), part("b")], "connections": [link("a", "b", "sends_to")]}
    result = repair(graph, [{"id": "p", **reach("never_reaches", ["a"], ["b"])}])
    assert result["complete"] is False
    assert result["repairs"] == []
    assert result["note"].startswith("Not everything was tried")


def test_200_parts_and_20_promises_within_3_seconds() -> None:
    rng = random.Random(152)  # noqa: S311
    zones = ["us-east-1a", "us-east-1b", "us-east-1c"]
    ids = [f"n{i}" for i in range(200)]
    nodes = [
        part(
            n, APPROVAL if i % 40 == 0 else "aws_instance", region="us-east-1", zones=[zones[i % 3]]
        )
        for i, n in enumerate(ids)
    ]
    connections = [
        link(rng.choice(ids), rng.choice(ids), rng.choice(["needs", "sends_to"]), f"l{i}")
        for i in range(400)
    ]
    kinds = ["never_reaches", "only_with_approval", "still_reaches", "keeps_working"]
    promises = []
    for i in range(20):
        chosen = rng.sample(ids, 6)
        kind = kinds[i % 4]
        if kind == "keeps_working":
            promises.append({"id": f"p{i}", **keeps(chosen[:3], "zone", "us-east-1a")})
        else:
            promises.append({"id": f"p{i}", **reach(kind, chosen[:3], chosen[3:])})
    graph = {"nodes": nodes, "connections": connections}
    answers = TestClient(create_app()).post(
        "/api/promises/check", json={"graph": graph, "promises": promises}
    )
    broken = next(a["id"] for a in answers.json()["answers"] if a["answer"] == "broken")
    start = perf_counter()
    result = repair(graph, promises, broken)
    assert perf_counter() - start < 3
    assert result["repairs"] or result["note"].startswith("Not everything was tried")


def test_many_second_zones_are_made_only_when_tried() -> None:
    # 1,111 parts in one zone and 889 parts in ten other zones of the same region give
    # 11,110,000 second zones: too many to make before the first is tried.
    def azure(i: int, zones: list[str]) -> Json:
        return part(f"p{i}", "azurerm_linux_web_app", "azure", region="westeurope", zones=zones)

    nodes = [azure(i, [f"z{i}"]) for i in range(1111)]
    nodes += [azure(i, [f"d{i}-{k}" for k in range(10)]) for i in range(1111, 2000)]
    loss = {"type": "zone", "value": "z0", "region": "westeurope"}
    promise = {"id": "p", "kind": "keeps_working", "parts": ["p0"], "loss": loss}
    request = RepairRequest.model_validate(
        {"graph": {"nodes": nodes, "connections": []}, "promises": [promise], "promise_id": "p"}
    )
    start = perf_counter()
    result = repair_module.repair_promise(request.graph, request.promises, "p")
    assert perf_counter() - start < 3
    changes = 1111 * 10_000
    assert result.combinations == changes + changes * (changes - 1) // 2
    assert [r.changes[0].node_id for r in result.repairs] == ["p0", "p0", "p0"]


# Every returned repair is checked again with the slow check of the promise tests.


def _slow(graph: Json, promise: Json) -> str:
    links = [(c["source"], c["target"], c["kind"]) for c in graph["connections"]]
    if promise["kind"] == "still_reaches":
        results = [_oracle(links, promise["sources"], [t], set())[0] for t in promise["targets"]]
        if all(r == "broken" for r in results):
            return "holds"
        return "broken" if "holds" in results else "cannot_tell"
    stop = set()
    if promise["kind"] == "only_with_approval":
        stop = {n["id"] for n in graph["nodes"] if n["kind"] == APPROVAL}
    return _oracle(links, promise["sources"], promise["targets"], stop)[0]


RANK = {"holds": 0, "cannot_tell": 1, "broken": 2}


@pytest.mark.parametrize("seed", range(6))
def test_every_repair_of_random_small_designs_is_checked_again(seed: int) -> None:
    rng = random.Random(1520 + seed)  # noqa: S311
    repaired = designs = 0
    while designs < 50:
        size = rng.randint(3, 6)
        ids = [f"p{i}" for i in range(size)]
        nodes = [part(n, APPROVAL if rng.random() < 0.2 else "aws_instance") for n in ids]
        links = [
            (s, t, rng.choice(["needs", "sends_to", "sends_to", "placed_in", "unknown"]))
            for _ in range(rng.randint(1, 7))
            if (s := rng.choice(ids)) != (t := rng.choice(ids))
        ]
        graph = {
            "nodes": nodes,
            "connections": [link(s, t, kind, f"l{i}") for i, (s, t, kind) in enumerate(links)],
        }
        promises = []
        for i in range(3):
            chosen = rng.sample(ids, 2)
            kind = rng.choice(["never_reaches", "only_with_approval", "still_reaches"])
            promises.append({"id": f"q{i}", **reach(kind, chosen[:1], chosen[1:])})
        before = [_slow(graph, p) for p in promises]
        if "broken" not in before:
            continue
        designs += 1
        target = promises[before.index("broken")]["id"]
        result = repair(graph, promises, target)
        assert len(result["repairs"]) <= 3
        for found in result["repairs"]:
            after = [_slow(found["graph"], p) for p in promises]
            case = (graph, promises, target, found["changes"])
            assert after[before.index("broken")] == "holds", case
            assert all(RANK[a] <= RANK[b] for a, b in zip(after, before, strict=True)), case
            assert 1 <= len(found["changes"]) <= 2
            Graph.model_validate(found["graph"])
            repaired += 1
    assert repaired >= 10


def _slow_keeps(graph: Json, promise: Json) -> str:
    links = [(c["source"], c["target"], c["kind"]) for c in graph["connections"]]
    if promise["kind"] == "keeps_working":
        (target,) = promise["parts"]
        return _needs_oracle(links, promise["loss"]["value"], target)
    return _slow(graph, promise)


@pytest.mark.parametrize("seed", range(4))
def test_every_repair_that_keeps_parts_working_is_checked_again(seed: int) -> None:
    rng = random.Random(1530 + seed)  # noqa: S311
    repaired = designs = 0
    while designs < 25:
        ids = [f"p{i}" for i in range(rng.randint(3, 6))]
        links = [
            (s, t, rng.choice(["needs", "needs", "unknown"]))
            for _ in range(rng.randint(1, 7))
            if (s := rng.choice(ids)) != (t := rng.choice(ids))
        ]
        graph = {
            "nodes": [part(n) for n in ids],
            "connections": [link(s, t, kind, f"l{i}") for i, (s, t, kind) in enumerate(links)],
        }
        lost, target = rng.sample(ids, 2)
        promises = [{"id": "k", **keeps([target], "node", lost)}]
        for i in range(2):
            chosen = rng.sample(ids, 2)
            kind = rng.choice(["never_reaches", "still_reaches"])
            promises.append({"id": f"q{i}", **reach(kind, chosen[:1], chosen[1:])})
        before = [_slow_keeps(graph, p) for p in promises]
        if before[0] != "broken":
            continue
        designs += 1
        result = repair(graph, promises, "k")
        for found in result["repairs"]:
            after = [_slow_keeps(found["graph"], p) for p in promises]
            case = (graph, promises, found["changes"])
            assert after[0] == "holds", case
            assert all(RANK[a] <= RANK[b] for a, b in zip(after, before, strict=True)), case
            Graph.model_validate(found["graph"])
            repaired += 1
    assert repaired >= 10
