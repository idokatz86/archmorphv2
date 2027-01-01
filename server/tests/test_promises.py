import random
from collections.abc import Iterator
from itertools import pairwise, product
from time import perf_counter
from typing import Any

import pytest
from fastapi.testclient import TestClient

from archmorph.agent_features import summarize_feature
from archmorph.app import create_app
from archmorph.graph import Graph
from archmorph.promises import PromiseRequest, check_promises
from archmorph.stress import Failure, analyze_failure

Json = dict[str, Any]
E = {"source": "test", "status": "observed"}
APPROVAL = "archmorph_approval_step"


def part(node_id: str, kind: str = "aws_instance", provider: str = "aws", **fields: Any) -> Json:
    return {
        "id": node_id,
        "name": node_id,
        "kind": kind,
        "provider": provider,
        "evidence": E,
        **fields,
    }


def link(source: str, target: str, kind: str = "needs", link_id: str | None = None) -> Json:
    return {
        "id": link_id or f"{source}>{target}",
        "source": source,
        "target": target,
        "evidence": E,
        "kind": kind,
        "kind_status": "observed",
    }


def check(graph: Json, *promises: Json) -> list[Json]:
    request = PromiseRequest.model_validate({"graph": graph, "promises": list(promises)})
    answers: list[Json] = check_promises(request.graph, request.promises).model_dump(mode="json")[
        "answers"
    ]
    return answers


def one(graph: Json, promise: Json) -> Json:
    return check(graph, {"id": "p", **promise})[0]


def reach(kind: str, sources: list[str], targets: list[str]) -> Json:
    return {"kind": kind, "sources": sources, "targets": targets}


def keeps(parts: list[str], loss_type: str, value: str | None = None) -> Json:
    loss = {"type": loss_type} if value is None else {"type": loss_type, "value": value}
    return {"kind": "keeps_working", "parts": parts, "loss": loss}


def test_never_reaches_broken_holds_and_circle() -> None:
    graph = {
        "nodes": [part("a"), part("b", "azurerm_linux_web_app", "azure"), part("c"), part("d")],
        "connections": [link("a", "b", "sends_to"), link("b", "c"), link("c", "a"), link("d", "a")],
    }
    broken = one(graph, reach("never_reaches", ["a"], ["c"]))
    assert broken["answer"] == "broken"
    assert broken["ways"] == [{"path": ["a", "b", "c"]}]

    holds = one(graph, reach("never_reaches", ["a"], ["d"]))
    assert holds["answer"] == "holds"
    assert holds["ways"] == [] and holds["missing"] == []
    assert holds["checked_parts"] == 3 and holds["checked_ways"] == 3
    assert holds["relies_on"][0] == "0 of 12 facts in the design were guessed, not read or stated."
    assert "cannot be checked" in holds["relies_on"][1]


def test_placement_is_no_way() -> None:
    graph = {
        "nodes": [part("vm"), part("subnet")],
        "connections": [link("vm", "subnet", "placed_in")],
    }
    assert one(graph, reach("never_reaches", ["vm"], ["subnet"]))["answer"] == "holds"


def test_unknown_link_beside_a_certain_way_is_broken_and_alone_cannot_tell() -> None:
    nodes = [part("agent"), part("mid"), part("db", "google_sql_database_instance", "gcp")]
    certain_and_unknown = {
        "nodes": nodes,
        "connections": [link("agent", "db", "unknown"), link("agent", "mid"), link("mid", "db")],
    }
    answer = one(certain_and_unknown, reach("never_reaches", ["agent"], ["db"]))
    assert answer["answer"] == "broken"
    assert answer["ways"] == [{"path": ["agent", "mid", "db"]}]

    only_unknown = {
        "nodes": nodes,
        "connections": [link("agent", "mid"), link("mid", "db", "unknown", "ref")],
    }
    answer = one(only_unknown, reach("never_reaches", ["agent"], ["db"]))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"] == [
        {
            "link_id": "ref",
            "fact": "What this link means is not known. If it carries requests or a need, "
            "db can be reached.",
        }
    ]
    assert answer["relies_on"] == []


def test_way_around_the_approval_beside_a_way_through_it() -> None:
    nodes = [part("agent"), part("ok", APPROVAL, "other"), part("tool"), part("db")]
    through = [link("agent", "ok", "sends_to"), link("ok", "db", "sends_to")]
    around = [link("agent", "tool", "sends_to"), link("tool", "db", "sends_to")]

    answer = one(
        {"nodes": nodes, "connections": through}, reach("only_with_approval", ["agent"], ["db"])
    )
    assert answer["answer"] == "holds"
    assert (
        one({"nodes": nodes, "connections": through}, reach("never_reaches", ["agent"], ["db"]))[
            "answer"
        ]
        == "broken"
    )

    answer = one(
        {"nodes": nodes, "connections": through + around},
        reach("only_with_approval", ["agent"], ["db"]),
    )
    assert answer["answer"] == "broken"
    assert answer["ways"] == [{"path": ["agent", "tool", "db"]}]

    unknown_around = [*through, link("agent", "tool", "unknown", "maybe"), link("tool", "db")]
    answer = one(
        {"nodes": nodes, "connections": unknown_around},
        reach("only_with_approval", ["agent"], ["db"]),
    )
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["link_id"] == "maybe"


def test_never_carries_out_has_two_ways() -> None:
    graph = {
        "nodes": [
            part("agent", "aws_bedrockagentcore_agent_runtime"),
            part("gateway", "archmorph_tool_gateway", "other"),
            part("bucket", "aws_s3_bucket"),
            part("mail", "archmorph_external", "other"),
            part("other_agent"),
        ],
        "connections": [
            link("agent", "gateway", "sends_to"),
            link("gateway", "bucket", "sends_to"),
            link("agent", "mail", "sends_to"),
            link("other_agent", "bucket", "sends_to"),
            link("other_agent", "mail", "unknown", "maybe"),
        ],
    }
    promise = {"kind": "never_carries_out", "data": ["bucket"], "exits": ["mail"]}
    answer = one(graph, promise | {"sources": ["agent", "other_agent"]})
    assert answer["answer"] == "broken"
    assert answer["ways"] == [{"path": ["agent", "gateway", "bucket"]}, {"path": ["agent", "mail"]}]

    answer = one(graph, promise | {"sources": ["other_agent"]})
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["link_id"] == "maybe"

    answer = one(graph, promise | {"sources": ["gateway"]})
    assert answer["answer"] == "holds"


def test_keeps_working_with_a_queue_and_a_load_balancer() -> None:
    graph = {
        "nodes": [
            part("lb", "aws_lb", region="us-east-1"),
            part("a", zones=["us-east-1a"], region="us-east-1"),
            part("b", zones=["us-east-1b"], region="us-east-1"),
            part("queue", "aws_sqs_queue", region="us-east-1"),
            part("worker", zones=["us-east-1a"], region="us-east-1"),
        ],
        "connections": [
            link("lb", "a", "sends_to"),
            link("lb", "b", "sends_to"),
            link("a", "queue", "sends_to"),
            link("b", "queue", "sends_to"),
            link("queue", "worker", "sends_to"),
        ],
    }
    answer = one(graph, keeps(["lb", "queue"], "node", "worker"))
    assert answer["answer"] == "holds"
    assert answer["weakened"] == []

    answer = one(graph, keeps(["lb"], "node", "a"))
    assert answer["answer"] == "holds"
    assert answer["weakened"] == ["lb"]

    answer = one(graph, keeps(["worker"], "node", "lb"))
    assert answer["answer"] == "broken"
    assert answer["status"] == "unreachable"
    assert answer["ways"] == [{"path": ["lb", "a", "queue", "worker"]}]
    assert answer["lost"] == {"type": "node", "value": "lb"}

    answer = one(graph, keeps(["lb"], "region", "us-east-1"))
    assert answer["answer"] == "broken"
    assert answer["status"] == "failed"


def test_any_zone_finds_a_zone_that_only_a_hidden_dependency_is_in() -> None:
    graph = {
        "nodes": [
            part("app", "google_cloud_run_v2_service", "gcp", region="europe-west1-b"),
            part("db", "google_sql_database_instance", "gcp", zones=["europe-west1-c"]),
            part(
                "spare",
                "google_compute_instance",
                "gcp",
                zones=["europe-west1-b", "europe-west1-c"],
            ),
        ],
        "connections": [link("app", "db")],
    }
    answer = one(graph, keeps(["app", "spare"], "any_zone"))
    assert answer["answer"] == "broken"
    assert answer["lost"] == {"type": "zone", "value": "europe-west1-b"}
    assert answer["ways"] == [{"path": ["app"]}]

    graph["nodes"][0]["region"] = "europe-west1"
    graph["nodes"][0]["zones"] = ["europe-west1-b", "europe-west1-c"]
    answer = one(graph, keeps(["app"], "any_zone"))
    assert answer["answer"] == "broken"
    assert answer["lost"] == {"type": "zone", "value": "europe-west1-c"}
    assert answer["ways"] == [{"path": ["db", "app"]}]
    assert answer["status"] == "failed"

    answer = one(graph, keeps(["spare"], "any_zone"))
    assert answer["answer"] == "holds"
    assert answer["weakened"] == ["spare"]


def test_keeps_working_cannot_tell_without_a_zone_even_behind_a_dependency() -> None:
    graph = {
        "nodes": [
            part("app", zones=["us-east-1a", "us-east-1b"]),
            part("cache"),
            part("db", zones=["us-east-1a", "us-east-1b"]),
        ],
        "connections": [link("app", "cache"), link("app", "db")],
    }
    answer = one(graph, keeps(["app"], "zone", "us-east-1a"))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"] == [
        {"node_id": "cache", "fact": "The zone of this part is not known."}
    ]

    graph["nodes"][2]["zones"] = ["us-east-1a"]
    assert one(graph, keeps(["app"], "zone", "us-east-1a"))["answer"] == "broken"

    answer = one(graph, keeps(["cache"], "zone", "us-east-1a"))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["node_id"] == "cache"


def test_keeps_working_cannot_tell_through_an_unknown_link() -> None:
    graph = {
        "nodes": [
            part("app", region="westeurope", provider="azure"),
            part("db", region="eastus", provider="azure"),
        ],
        "connections": [link("app", "db", "unknown", "ref")],
    }
    answer = one(graph, keeps(["app"], "region", "East US"))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["link_id"] == "ref"

    # If the link carries requests, db is not reached once app is lost.
    answer = one(graph, keeps(["db"], "region", "westeurope"))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"] == [
        {
            "link_id": "ref",
            "fact": "What this link means is not known. If app sends requests to db, "
            "db may not be reached.",
        }
    ]

    # A sender that surely stays still reaches db.
    graph["nodes"].append(part("web", region="eastus", provider="azure"))
    graph["connections"].append(link("web", "db", "sends_to"))
    answer = one(graph, keeps(["db"], "region", "westeurope"))
    assert answer["answer"] == "holds"


def test_keeps_working_way_follows_the_rules_of_a_queue() -> None:
    # The queue keeps what it sends, so it stops through middle, not through worker.
    graph = {
        "nodes": [part("queue", "aws_sqs_queue"), part("middle"), part("worker")],
        "connections": [
            link("queue", "worker", "sends_to"),
            link("queue", "middle"),
            link("middle", "worker"),
        ],
    }
    answer = one(graph, keeps(["queue"], "node", "worker"))
    assert answer["answer"] == "broken"
    assert answer["ways"] == [{"path": ["worker", "middle", "queue"]}]


def test_any_zone_loses_each_azure_zone_of_each_region() -> None:
    def vm(name: str, region: str | None, zone: str) -> Json:
        return part(name, "azurerm_linux_virtual_machine", "azure", region=region, zones=[zone])

    graph = {
        "nodes": [
            part("lb", "azurerm_lb", "azure", region="westeurope", zones=["1", "2"]),
            vm("one", "westeurope", "1"),
            vm("two", "westeurope", "2"),
            vm("far", "northeurope", "1"),
        ],
        "connections": [link("lb", "one", "sends_to"), link("lb", "two", "sends_to")],
    }
    answer = one(graph, keeps(["lb"], "any_zone"))
    assert answer["answer"] == "holds"
    assert any("one subscription" in item for item in answer["relies_on"])

    graph["connections"].append(link("lb", "far", "needs"))
    answer = one(graph, keeps(["lb"], "any_zone"))
    assert answer["answer"] == "broken"
    assert answer["lost"] == {"type": "zone", "value": "1", "region": "northeurope"}

    graph["nodes"][3]["region"] = None
    answer = one(graph, keeps(["lb"], "any_zone"))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["node_id"] == "far"
    only = {"nodes": [graph["nodes"][3]], "connections": []}
    assert one(only, keeps(["far"], "any_zone"))["answer"] == "cannot_tell"


@pytest.mark.parametrize(
    ("promises", "message"),
    [
        ([], "Collection is too short"),
        ([{"id": "p", **reach("never_reaches", ["a"], ["ghost"])}], "ghost is not in the design"),
        ([{"id": "p", **reach("never_reaches", [], ["b"])}], "sources"),
        ([{"id": "p", **reach("never_reaches", ["a"], ["a"])}], "both a source and a target"),
        (
            [
                {
                    "id": "p",
                    "kind": "never_carries_out",
                    "sources": ["a"],
                    "data": ["b"],
                    "exits": ["a"],
                }
            ],
            "both a source and a target",
        ),
        ([{"id": "p", **keeps(["a"], "zone", "us-west-2a")}], "does not match any node"),
        ([{"id": "p", **keeps(["a"], "region", "mars")}], "does not match any node"),
        ([{"id": "p", **keeps(["a"], "any_zone")}], "no zone to lose"),
        ([{"id": "p", **keeps(["a"], "node", "ghost")}], "ghost is not in the design"),
        (
            [{"id": "p", **keeps(["a"], "any_zone")}],
            "any_zone can lose at most 12 zones one at a time; this design has 13.",
        ),
        ([{"id": "p", **keeps(["a"], "zone")}], "keeps_working.loss"),
        (
            [{"id": f"p{i}", **reach("never_reaches", ["a"], ["b"])} for i in range(21)],
            "Collection is too long",
        ),
        ([{"id": "p", **reach("never_reaches", ["a"], ["b"])}] * 2, "Two promises"),
        ([{"id": "p", "kind": "always_fast", "parts": ["a"]}], "body.promises.0"),
    ],
)
def test_clear_422_errors(promises: list[Json], message: str) -> None:
    graph: Json = {"nodes": [part("a", region="us-east-1"), part("b", region="us-east-1")]}
    if "13" in message:
        zones = [f"us-east-1{chr(97 + i)}" for i in range(13)]
        graph["nodes"] += [part("c", zones=zones[:7]), part("d", zones=zones[7:])]
    response = TestClient(create_app()).post(
        "/api/promises/check", json={"graph": graph, "promises": promises}
    )
    assert response.status_code == 422
    assert message in response.text


def test_twenty_promises_on_the_largest_design_are_fast() -> None:
    rng = random.Random(150)  # noqa: S311
    zones = [f"us-east-1{chr(97 + i)}" for i in range(12)]
    nodes = [
        part(
            f"n{i}",
            APPROVAL if i % 50 == 0 else "aws_instance",
            region="us-east-1",
            zones=[rng.choice(zones)],
        )
        for i in range(2000)
    ]
    kinds = ["needs", "sends_to", "placed_in", "unknown"]
    connections = [
        link(f"n{rng.randrange(2000)}", f"n{rng.randrange(2000)}", rng.choice(kinds), f"l{i}")
        for i in range(5000)
    ]
    ids = [f"n{i}" for i in range(2000)]

    def picks() -> tuple[list[str], list[str]]:
        chosen = rng.sample(ids, 40)
        return chosen[:20], chosen[20:]

    promises = []
    for i in range(20):
        sources, targets = picks()
        kind = ["never_reaches", "only_with_approval", "never_carries_out", "keeps_working"][i % 4]
        if kind == "never_carries_out":
            promises.append(
                {
                    "id": f"p{i}",
                    "kind": kind,
                    "sources": sources,
                    "data": targets[:10],
                    "exits": targets[10:],
                }
            )
        elif kind == "keeps_working":
            promises.append({"id": f"p{i}", **keeps(sources, "any_zone")})
        else:
            promises.append({"id": f"p{i}", **reach(kind, sources, targets)})
    graph = {"nodes": nodes, "connections": connections}
    client = TestClient(create_app())
    start = perf_counter()
    response = client.post("/api/promises/check", json={"graph": graph, "promises": promises})
    assert perf_counter() - start < 6  # Shared CI machines are slow.
    assert response.status_code == 200
    assert len(response.json()["answers"]) == 20


# A second opinion that shares no code with the module: try every simple way.


def _ways(
    links: list[tuple[str, str, str]], source: str, stop: set[str]
) -> list[tuple[list[str], bool]]:
    """Every simple way from ``source`` along links that are not placement, and whether it
    is certain. A part in ``stop`` ends a way."""
    found: list[tuple[list[str], bool]] = []

    def walk(path: list[str], certain: bool) -> None:
        found.append((path, certain))
        if len(path) > 1 and path[-1] in stop:
            return
        for start, end, kind in links:
            if start == path[-1] and end not in path and kind != "placed_in":
                walk([*path, end], certain and kind != "unknown")

    walk([source], True)
    return found


def _oracle(
    links: list[tuple[str, str, str]], sources: list[str], targets: list[str], stop: set[str]
) -> tuple[str, int]:
    certain = [
        len(p) for s in sources for p, sure in _ways(links, s, stop) if sure and p[-1] in targets
    ]
    if certain:
        return "broken", min(certain)
    if any(p[-1] in targets for s in sources for p, _ in _ways(links, s, stop)):
        return "cannot_tell", 0
    return "holds", 0


def _real_way(path: list[str], links: list[tuple[str, str, str]], stop: set[str]) -> bool:
    certain = {(s, t) for s, t, kind in links if kind in {"needs", "sends_to"}}
    return all(pair in certain for pair in pairwise(path)) and not stop & set(path[1:-1])


@pytest.mark.parametrize("seed", range(10))
def test_second_opinion_on_random_small_designs(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311
    for _ in range(100):
        size = rng.randint(2, 8)
        ids = [f"p{i}" for i in range(size)]
        nodes = [
            part(
                node_id,
                APPROVAL if rng.random() < 0.2 else "aws_instance",
                rng.choice(["aws", "azure", "gcp"]),
            )
            for node_id in ids
        ]
        links = [
            (
                rng.choice(ids),
                rng.choice(ids),
                rng.choice(["needs", "sends_to", "placed_in", "unknown"]),
            )
            for _ in range(rng.randint(0, 14))
        ]
        graph = {
            "nodes": nodes,
            "connections": [link(s, t, kind, f"l{i}") for i, (s, t, kind) in enumerate(links)],
        }
        approvals = {n["id"] for n in nodes if n["kind"] == APPROVAL}
        shuffled = rng.sample(ids, size)
        cut = rng.randint(1, size - 1)
        sources, targets = shuffled[:cut], shuffled[cut:]
        targets = targets[: rng.randint(1, len(targets))]

        for kind, stop in (("never_reaches", set()), ("only_with_approval", approvals)):
            answer = one(graph, reach(kind, sources, targets))
            expected, length = _oracle(links, sources, targets, stop)
            assert answer["answer"] == expected, (graph, kind, sources, targets)
            if expected == "broken":
                (way,) = answer["ways"]
                assert way["path"][0] in sources and way["path"][-1] in targets
                assert len(way["path"]) == length
                assert _real_way(way["path"], links, stop)

        if len(targets) < 2:
            continue
        data, exits = targets[: len(targets) // 2], targets[len(targets) // 2 :]
        answer = one(
            graph, {"kind": "never_carries_out", "sources": sources, "data": data, "exits": exits}
        )
        results = [
            (_oracle(links, [s], data, set()), _oracle(links, [s], exits, set())) for s in sources
        ]
        sums = [a[1] + b[1] for a, b in results if a[0] == b[0] == "broken"]
        if sums:
            assert answer["answer"] == "broken"
            to_data, to_exit = answer["ways"]
            assert len(to_data["path"]) + len(to_exit["path"]) == min(sums)
            assert to_data["path"][0] == to_exit["path"][0]
            assert to_data["path"][-1] in data and to_exit["path"][-1] in exits
            assert _real_way(to_data["path"], links, set()) and _real_way(
                to_exit["path"], links, set()
            )
        elif any(a[0] != "holds" and b[0] != "holds" for a, b in results):
            assert answer["answer"] == "cannot_tell"
        else:
            assert answer["answer"] == "holds"


def test_azure_zones_without_any_known_region() -> None:
    def vm(name: str, *zones: str) -> Json:
        return part(name, "azurerm_linux_virtual_machine", "azure", zones=list(zones))

    graph = {
        "nodes": [
            vm("both", "1", "2"),
            vm("one", "1"),
            vm("app"),
            vm("user"),
            vm("fine", "1", "2"),
        ],
        "connections": [link("user", "app"), link("fine", "both")],
    }
    for name, place in (("one", "one"), ("app", "app"), ("user", "user")):
        answer = one(graph, keeps([name], "any_zone"))
        assert answer["answer"] == "cannot_tell", name
        assert place in {m["node_id"] for m in answer["missing"]}
    # No single zone stops a part in two zones, whatever their region is.
    for loss in (("any_zone", None), ("zone", "1")):
        graph["nodes"][4]["region"] = "westeurope" if loss[1] else None
        if loss[1]:
            promise = keeps(["fine"], "zone", "1")
            promise["loss"]["region"] = "westeurope"
        else:
            promise = keeps(["fine"], "any_zone")
        assert one(graph, promise)["answer"] == "holds", loss


def test_losing_a_region_that_only_an_unknown_part_may_be_in() -> None:
    graph = {
        "nodes": [
            part("app", region="us-east-1"),
            part("dep"),
            part("alone", region="us-east-1"),
        ],
        "connections": [link("app", "dep")],
    }
    answer = one(graph, keeps(["app"], "region", "us-west-2"))
    assert answer["answer"] == "cannot_tell"
    assert [m["node_id"] for m in answer["missing"]] == ["dep"]
    # Here the unknown part does not matter, so the place may be a typing error.
    with pytest.raises(ValueError, match="does not match any node"):
        one(graph, keeps(["alone"], "region", "us-west-2"))


@pytest.mark.parametrize(
    ("provider", "home", "away", "zones"),
    [
        ("aws", "us-east-1", "us-west-2", ["us-east-1a", "us-east-1b"]),
        ("gcp", "us-central1", "europe-west1", ["us-central1-a", "us-central1-b"]),
        ("azure", "westeurope", "northeurope", ["1", "2"]),
    ],
)
def test_a_zone_cannot_hold_a_part_of_another_region(
    provider: str, home: str, away: str, zones: list[str]
) -> None:
    app = part("app", "app", provider, region=home, zones=zones)
    graph = {"nodes": [app, part("dep", "app", provider)], "connections": [link("app", "dep")]}
    promise = keeps(["app"], "zone", zones[0])
    if provider == "azure":
        promise["loss"]["region"] = home
    for region, expected in ((away, "holds"), (home, "cannot_tell"), (None, "cannot_tell")):
        graph["nodes"][1]["region"] = region
        assert one(graph, promise)["answer"] == expected, region
    # The region of an Azure zone may be left out when the design has zones in one region only.
    promise["loss"].pop("region", None)
    graph["nodes"][1]["region"] = away
    assert one(graph, promise)["answer"] == "holds"


@pytest.mark.parametrize(
    ("provider", "zone", "home", "away"),
    [
        ("aws", "us-east-1a", "us-east-1", "us-west-2"),
        ("gcp", "us-central1-a", "us-central1", "europe-west1"),
    ],
)
def test_a_zone_name_tells_the_region(provider: str, zone: str, home: str, away: str) -> None:
    there = part("there", "app", provider, region=away)
    graph = {"nodes": [part("app", "app", provider, zones=[zone]), there], "connections": []}
    assert one(graph, keeps(["app"], "region", home))["answer"] == "broken"
    assert one(graph, keeps(["app"], "region", away))["answer"] == "holds"


def test_a_blank_region_of_a_zone_is_refused() -> None:
    nodes = [
        part(name, "azurerm_linux_virtual_machine", "azure", region=name, zones=["1"])
        for name in ("westeurope", "northeurope")
    ]
    promise = keeps(["westeurope"], "zone", "1")
    promise["loss"]["region"] = " "
    with TestClient(create_app()) as client:
        body = {"graph": {"nodes": nodes, "connections": []}, "promises": [{"id": "p", **promise}]}
        response = client.post("/api/promises/check", json=body)
    assert response.status_code == 422
    assert "blank" in response.json()["detail"]


def test_keeps_working_does_not_hold_on_a_hidden_doubt() -> None:
    # A load balancer that is only weakened, with a link of unknown meaning to a lost part.
    graph = {
        "nodes": [part("lb", "aws_lb"), part("a"), part("b"), part("db")],
        "connections": [
            link("lb", "a", "sends_to"),
            link("lb", "b", "sends_to"),
            link("lb", "db", "unknown", "ref"),
        ],
    }
    answer = one(graph, keeps(["lb"], "node", "a"))
    assert answer["answer"] == "holds"
    answer = one(graph, keeps(["lb"], "node", "db"))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["link_id"] == "ref"

    # A doubt that shows only once the first doubt has stopped a part.
    graph = {
        "nodes": [part("app"), part("api"), part("cache"), part("db")],
        "connections": [
            link("app", "api", "unknown", "first"),
            link("api", "cache", "unknown", "second"),
            link("cache", "db"),
        ],
    }
    answer = one(graph, keeps(["app"], "node", "db"))
    assert answer["answer"] == "cannot_tell"
    assert [m["link_id"] for m in answer["missing"]] == ["first", "second"]


def test_keeps_working_ways_are_whole_and_shortened_once() -> None:
    chain = [f"c{i:02}" for i in range(30)]
    graph = {
        "nodes": [part(n) for n in [*chain, "far", "near"]],
        "connections": [
            *(link(a, b) for a, b in pairwise(chain)),
            link("far", chain[0], "needs"),
            link("near", chain[-2], "sends_to"),
            link("near", "far", "needs"),
        ],
    }
    answer = one(graph, keeps(["far", "c00"], "node", chain[-1]))
    assert answer["answer"] == "broken"
    (way,) = answer["ways"]
    assert way["path_shortened"] is True
    assert way["path"][0] == chain[-1] and way["path"][-1] == "c00"

    # An unreachable part: the way begins at what was lost, not at the part that failed.
    graph = {
        "nodes": [part("db"), part("app"), part("worker")],
        "connections": [link("app", "db"), link("app", "worker", "sends_to")],
    }
    answer = one(graph, keeps(["worker"], "node", "db"))
    assert answer["status"] == "unreachable"
    assert answer["ways"] == [{"path": ["db", "app", "worker"]}]


def test_unreachable_way_is_shortest_from_what_was_lost() -> None:
    # "far" fails three steps from the loss and sends straight to "t"; the requests from
    # the lost part reach "t" in three steps, which is the shorter whole way.
    graph = {
        "nodes": [part(n) for n in ["lost", "d", "c", "far", "m1", "m2", "t"]],
        "connections": [
            link("far", "c"),
            link("c", "d"),
            link("d", "lost"),
            link("far", "t", "sends_to"),
            link("lost", "m1", "sends_to"),
            link("m1", "m2", "sends_to"),
            link("m2", "t", "sends_to"),
        ],
    }
    answer = one(graph, keeps(["t"], "node", "lost"))
    assert answer["status"] == "unreachable"
    assert answer["ways"] == [{"path": ["lost", "m1", "m2", "t"]}]


def test_stand_ins_never_share_an_id_with_a_part() -> None:
    graph = {
        "nodes": [part("app"), part("spare0:receiver"), part("survivor")],
        "connections": [
            link("app", "spare0:receiver", "sends_to"),
            link("app", "survivor", "unknown", "ref"),
        ],
    }
    answer = one(graph, keeps(["app"], "node", "spare0:receiver"))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["link_id"] == "ref"


def test_a_proof_counts_only_the_facts_of_the_design() -> None:
    graph = {
        "nodes": [part("a"), part("lb", "aws_lb"), part("b")],
        "connections": [link("a", "lb")],
    }
    answer = one(graph, reach("never_reaches", ["b"], ["a"]))
    assert answer["relies_on"][0].startswith("0 of 5 facts")


def test_a_part_with_a_long_id_can_be_lost() -> None:
    long_id = "n" * 200
    graph = {"nodes": [part(long_id), part("app")], "connections": [link("app", long_id)]}
    answer = one(graph, keeps(["app"], "node", long_id))
    assert answer["answer"] == "broken"


def _needs_oracle(links: list[tuple[str, str, str]], lost: str, target: str) -> str:
    """A part stops when it needs the lost part through certain needs, and may stop
    through links of unknown meaning. It may also not be reached when links of unknown
    meaning lead to it from a part that may stop, if they carry requests."""
    for p, certain in _ways([(s, t, k) for s, t, k in links if k != "sends_to"], target, set()):
        if p[-1] == lost and certain:
            return "broken"
    parts = {lost, target} | {s for s, _, _ in links} | {t for _, t, _ in links}
    may_stop = {n for n in parts if any(p[-1] == lost for p, _ in _ways(links, n, set()))}
    unknown = [(s, t, k) for s, t, k in links if k == "unknown"]
    if target in may_stop or any(
        p[-1] == target for n in may_stop for p, _ in _ways(unknown, n, set())
    ):
        return "cannot_tell"
    return "holds"


@pytest.mark.parametrize("seed", range(10))
def test_second_opinion_on_keeps_working(seed: int) -> None:
    rng = random.Random(100 + seed)  # noqa: S311
    for _ in range(100):
        size = rng.randint(2, 7)
        ids = [f"p{i}" for i in range(size)]
        links = [
            (s, t, rng.choice(["needs", "unknown"]))
            for _ in range(rng.randint(0, 10))
            if (s := rng.choice(ids)) != (t := rng.choice(ids))
        ]
        graph = {
            "nodes": [part(n) for n in ids],
            "connections": [link(s, t, kind, f"l{i}") for i, (s, t, kind) in enumerate(links)],
        }
        lost, target = rng.sample(ids, 2)
        answer = one(graph, keeps([target], "node", lost))
        assert answer["answer"] == _needs_oracle(links, lost, target), (links, lost, target)


def _worlds(graph: Json) -> Iterator[Json]:
    """The design with each possible meaning of each link of unknown meaning."""
    known = [c for c in graph["connections"] if c["kind"] != "unknown"]
    unknown = [c for c in graph["connections"] if c["kind"] == "unknown"]
    for kinds in product([None, "needs", "sends_to", "placed_in"], repeat=len(unknown)):
        meant = [c | {"kind": k} for c, k in zip(unknown, kinds, strict=True) if k]
        yield {"nodes": graph["nodes"], "connections": [*known, *meant]}


@pytest.mark.parametrize("seed", range(10))
def test_keeps_working_is_right_whatever_the_unknown_links_mean(seed: int) -> None:
    rng = random.Random(500 + seed)  # noqa: S311
    careful = 0
    for _ in range(60):
        ids = [f"p{i}" for i in range(rng.randint(2, 6))]
        kinds = ["aws_instance", "aws_instance", "aws_lb", "aws_sqs_queue", "aws_subnet"]
        links: list[Json] = []
        for i in range(rng.randint(1, 9)):
            s, t = rng.sample(ids, 2)
            free = sum(c["kind"] == "unknown" for c in links) < 3
            choice = ["needs", "sends_to", "sends_to", "placed_in", *(["unknown"] * 3 * free)]
            links.append(link(s, t, rng.choice(choice), f"l{i}"))
        graph = {"nodes": [part(n, rng.choice(kinds)) for n in ids], "connections": links}
        lost, target = rng.sample(ids, 2)
        answer = one(graph, keeps([target], "node", lost))
        ends = set()
        for world in _worlds(graph):
            result = analyze_failure(
                Graph.model_validate(world), Failure(type="node", value=lost), paths=False
            )
            status = {e.node_id: e.status for e in result.affected}.get(target)
            ends.add(status in {"failed", "unreachable"})
        case = (graph, lost, target, answer)
        if answer["answer"] == "broken":
            assert ends == {True}, case
        elif answer["answer"] == "holds":
            assert ends == {False}, case
        else:
            assert all("link_id" in m for m in answer["missing"]), case
            careful += len(ends) == 1
    # Too careful is allowed, but it must stay rare.
    assert careful <= 3


def test_a_load_balancer_that_does_not_say_where_it_sends_requests() -> None:
    graph = {
        "nodes": [part("user"), part("lb", "aws_lb"), part("app"), part("db")],
        "connections": [
            link("user", "lb", "sends_to"),
            link("app", "lb", "needs"),
            link("app", "db", "needs"),
        ],
    }
    answer = one(graph, reach("never_reaches", ["user"], ["db"]))
    assert answer["answer"] == "cannot_tell"
    assert answer["missing"][0]["node_id"] == "lb"
    graph["connections"].append(link("lb", "other", "sends_to"))
    graph["nodes"].append(part("other"))
    assert one(graph, reach("never_reaches", ["user"], ["db"]))["answer"] == "holds"


def test_a_link_to_a_data_centre_carries_requests_both_ways() -> None:
    graph = {
        "nodes": [
            part("agent"),
            part("vpn", "azurerm_virtual_network_gateway", "azure"),
            part("tunnel", "azurerm_virtual_network_gateway_connection", "azure"),
            part("company", "archmorph_on_premises", "other"),
            part("other"),
        ],
        "connections": [
            link("agent", "vpn", "sends_to"),
            link("tunnel", "vpn", "needs"),
            link("tunnel", "company", "sends_to"),
        ],
    }
    answer = one(graph, reach("never_reaches", ["agent"], ["company"]))
    assert answer["answer"] == "cannot_tell"
    assert [item["node_id"] for item in answer["missing"]] == ["vpn"]
    assert "both ways" in answer["missing"][0]["fact"]
    assert one(graph, reach("never_reaches", ["company"], ["other"]))["answer"] == "holds"
    # The company's side may also send requests into the cloud.
    back = one(graph, reach("never_reaches", ["company"], ["agent"]))
    assert back["answer"] == "cannot_tell"
    assert {item["node_id"] for item in back["missing"]} <= {"vpn", "tunnel"}
    graph["connections"][1]["kind"] = "unknown"
    assert one(graph, reach("never_reaches", ["agent"], ["company"]))["answer"] == "cannot_tell"
    graph["connections"][1]["kind"] = "needs"
    # A link of unknown meaning that is there is the missing fact, not the way back beside it.
    graph["connections"].append(link("vpn", "tunnel", "unknown", "why"))
    known = one(graph, reach("never_reaches", ["agent"], ["company"]))
    assert [item.get("link_id") for item in known["missing"]] == ["why"]
    graph["connections"].pop()
    # A load balancer beside the tunnel is not blamed for the way back through it.
    graph["nodes"].append(part("lb", "aws_lb"))
    graph["connections"].append(link("vpn", "lb", "sends_to"))
    beside = one(graph, reach("never_reaches", ["lb"], ["vpn"]))
    assert [item["node_id"] for item in beside["missing"]] == ["vpn"]
    graph["connections"].append(link("vpn", "tunnel", "sends_to"))
    assert one(graph, reach("never_reaches", ["agent"], ["company"]))["answer"] == "broken"


def test_summary_of_a_holding_promise_names_its_limits() -> None:
    graph = {"nodes": [part("a"), part("b")], "connections": []}
    output = {"answers": check(graph, {"id": "p", **reach("never_reaches", ["a"], ["b"])})}
    summary = summarize_feature("check_promises", output)
    assert summary.startswith("p: holds.")
    assert "cannot be checked" in summary


def marks(*names: str, status: str = "stated") -> list[Json]:
    return [{"name": name, "evidence": {"source": "test", "status": status}} for name in names]


def test_a_mark_stands_for_every_part_that_has_it() -> None:
    graph = {
        "nodes": [
            part("agent", "aws_bedrockagentcore_agent_runtime"),
            part("db", "aws_db_instance", marks=marks("sensitive")),
            part("notes", "aws_s3_bucket"),
            part("mail", "aws_sesv2_email_identity", marks=marks("way_out", status="inferred")),
        ],
        "connections": [link("agent", "db", "sends_to"), link("agent", "mail", "sends_to")],
    }
    promise = {
        "kind": "never_carries_out",
        "sources": ["agent"],
        "data": {"mark": "sensitive"},
        "exits": {"mark": "way_out"},
    }
    answer = one(graph, promise)
    assert answer["answer"] == "broken"
    assert answer["ways"] == [{"path": ["agent", "db"]}, {"path": ["agent", "mail"]}]

    graph["connections"] = [link("agent", "notes", "sends_to"), link("agent", "mail", "sends_to")]
    answer = one(graph, promise)
    # Holds only for the parts that are marked, and says so.
    assert answer["answer"] == "holds"
    assert answer["relies_on"][0].startswith("Only the parts marked sensitive were taken")

    answer = one(
        graph, {"kind": "never_reaches", "sources": ["agent"], "targets": {"mark": "way_out"}}
    )
    assert answer["answer"] == "broken"


def test_a_mark_that_no_part_has_cannot_tell_never_holds() -> None:
    graph = {"nodes": [part("agent"), part("db", "aws_db_instance")], "connections": []}
    for promise in [
        {"kind": "never_reaches", "sources": ["agent"], "targets": {"mark": "sensitive"}},
        {
            "kind": "never_carries_out",
            "sources": ["agent"],
            "data": {"mark": "sensitive"},
            "exits": ["db"],
        },
    ]:
        answer = one(graph, promise)
        assert answer["answer"] == "cannot_tell"
        assert answer["missing"] == [
            {
                "fact": "No part in the design is marked sensitive. Mark the parts that are, or "
                "name them."
            }
        ]
    # The source itself does not count: a part does not reach itself.
    graph["nodes"][0]["marks"] = marks("sensitive")
    promise = {"kind": "never_reaches", "sources": ["agent"], "targets": {"mark": "sensitive"}}
    assert one(graph, promise)["answer"] == "cannot_tell"


def test_a_marked_source_may_be_reached_by_another_source() -> None:
    graph = {
        "nodes": [
            part("a", marks=marks("sensitive")),
            part("b", marks=marks("sensitive")),
            part("c"),
        ],
        "connections": [link("a", "b", "sends_to")],
    }
    promise = {
        "kind": "never_reaches",
        "sources": ["a", "b", "c"],
        "targets": {"mark": "sensitive"},
    }
    answer = one(graph, promise)
    assert answer["answer"] == "broken"
    assert answer["ways"] == [{"path": ["a", "b"]}]

    graph["connections"] = [link("c", "a", "unknown", "why")]
    answer = one(graph, promise)
    assert answer["answer"] == "cannot_tell"
    assert [item["link_id"] for item in answer["missing"]] == ["why"]

    graph["connections"] = []
    answer = one(graph, promise)
    assert answer["answer"] == "holds"
    assert answer["checked_parts"] == 3


def test_guessed_marks_are_counted_as_guessed_facts() -> None:
    graph = {"nodes": [part("a"), part("b", marks=marks("way_out", status="inferred"))]}
    answer = one(graph, reach("never_reaches", ["a"], ["b"]))
    assert answer["answer"] == "holds"
    assert "1 of 3 facts in the design were guessed" in answer["relies_on"][0]


def test_marks_are_checked_like_every_other_fact() -> None:
    with pytest.raises(ValueError, match="each mark only once"):
        Graph.model_validate({"nodes": [part("a", marks=marks("way_out", "way_out"))]})
    with pytest.raises(ValueError):
        Graph.model_validate({"nodes": [part("a", marks=marks("public"))]})
    with pytest.raises(ValueError):
        PromiseRequest.model_validate(
            {
                "graph": {"nodes": [part("a"), part("b")]},
                "promises": [
                    {
                        "id": "p",
                        "kind": "keeps_working",
                        "parts": {"mark": "sensitive"},
                        "loss": {"type": "node", "value": "b"},
                    }
                ],
            }
        )
    # A design without marks is saved as before.
    assert "marks" not in Graph.model_validate({"nodes": [part("a")]}).model_dump()["nodes"][0]


def test_marks_answer_the_same_on_rest() -> None:
    graph = {
        "nodes": [part("agent"), part("db", marks=marks("sensitive"))],
        "connections": [link("agent", "db")],
    }
    promise = {
        "id": "p",
        "kind": "never_reaches",
        "sources": ["agent"],
        "targets": {"mark": "sensitive"},
    }
    response = TestClient(create_app()).post(
        "/api/promises/check", json={"graph": graph, "promises": [promise]}
    )
    assert response.status_code == 200
    assert response.json()["answers"] == check(graph, promise)


def test_the_shortest_witness_is_chosen_by_its_full_length() -> None:
    # Both ways are longer than an answer shows, so only their full lengths tell them apart.
    long = [f"a{index}" for index in range(30)]
    short = [f"b{index}" for index in range(20)]
    graph = {
        "nodes": [
            part("a", marks=marks("sensitive")),
            part("b", marks=marks("sensitive")),
            *[part(node_id) for node_id in [*long, *short]],
            part("x", marks=marks("sensitive")),
            part("y", marks=marks("sensitive")),
        ],
        "connections": [
            link(source, target, "sends_to")
            for chain in (["a", *long, "x"], ["b", *short, "y"])
            for source, target in pairwise(chain)
        ],
    }
    promise = {"kind": "never_reaches", "sources": ["a", "b"], "targets": {"mark": "sensitive"}}
    answer = one(graph, promise)
    assert answer["answer"] == "broken"
    assert answer["ways"][0]["path"][0] == "b"
    assert answer["ways"][0]["path"][-1] == "y"
