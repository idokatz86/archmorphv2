from random import Random
from time import perf_counter
from typing import Literal

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.graph import Connection, Evidence, Graph, LinkKind, Node, Provider
from archmorph.stress import Failure, analyze_failure

EVIDENCE = Evidence(source="test", status="observed")


def node(
    node_id: str,
    *,
    region: str | None = None,
    zones: list[str] | None = None,
    provider: Provider = "aws",
) -> Node:
    return Node(
        id=node_id,
        name=node_id,
        kind="aws_lambda_function",
        provider=provider,
        region=region,
        zones=zones or [],
        evidence=EVIDENCE,
    )


def edge(source: str, target: str) -> Connection:
    return Connection(id=f"{source}->{target}", source=source, target=target, evidence=EVIDENCE)


def test_failure_spreads_to_dependents_with_shortest_stable_paths_and_cycles() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["root", "b", "a", "end", "safe"]],
        connections=[
            edge("b", "root"),
            edge("a", "root"),
            edge("end", "b"),
            edge("end", "a"),
            edge("root", "end"),
        ],
    )

    result = analyze_failure(graph, Failure(type="node", value="root"))
    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("a", "failed", ["root", "a"]),
        ("b", "failed", ["root", "b"]),
        ("end", "failed", ["root", "a", "end"]),
        ("root", "failed", ["root"]),
    ]
    assert (result.total, result.affected_count, result.unaffected_count, result.unknown) == (
        5,
        4,
        1,
        [],
    )

    reversed_graph = Graph(
        nodes=list(reversed(graph.nodes)), connections=list(reversed(graph.connections))
    )
    assert analyze_failure(reversed_graph, Failure(type="node", value="root")) == result


def test_zone_failure_distinguishes_failed_degraded_and_unknown() -> None:
    graph = Graph(
        nodes=[
            node("lost", zones=["zone-a"]),
            node("partial", zones=["zone-a", "zone-b"]),
            node("consumer", zones=["zone-b"]),
            node("both", zones=["zone-b"]),
            node("unknown"),
            node("known-affected"),
            node("safe", zones=["zone-b"]),
        ],
        connections=[
            edge("consumer", "partial"),
            edge("both", "partial"),
            edge("both", "lost"),
            edge("known-affected", "partial"),
        ],
    )
    result = analyze_failure(graph, Failure(type="zone", value="zone-a"))
    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("both", "failed", ["lost", "both"]),
        ("consumer", "degraded", ["partial", "consumer"]),
        ("known-affected", "degraded", ["partial", "known-affected"]),
        ("lost", "failed", ["lost"]),
        ("partial", "degraded", ["partial"]),
    ]
    assert result.unknown == ["known-affected", "unknown"]
    assert (result.total, result.affected_count, result.unaffected_count) == (7, 5, 1)


def test_region_failure_and_missing_region() -> None:
    graph = Graph(nodes=[node("lost", region="east"), node("unknown"), node("safe", region="west")])
    result = analyze_failure(graph, Failure(type="region", value="east"))
    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("lost", "failed", ["lost"])
    ]
    assert result.unknown == ["unknown"]
    assert result.unaffected_count == 1


@pytest.mark.parametrize("kind", ["node", "zone", "region"])
def test_unmatched_failure_is_an_error(kind: Literal["node", "zone", "region"]) -> None:
    graph = Graph(nodes=[node("known", region="east", zones=["zone-a"])])
    with pytest.raises(ValueError, match="does not match"):
        analyze_failure(graph, Failure(type=kind, value="missing"))


def test_api_and_validation() -> None:
    client = TestClient(create_app())
    graph = Graph(nodes=[node("known", region="east")])
    request = {"graph": graph.model_dump(), "failure": {"type": "region", "value": "east"}}
    response = client.post("/api/stress/failure", json=request)
    assert response.status_code == 200
    assert response.json() == {
        "affected": [{"node_id": "known", "status": "failed", "path": ["known"]}],
        "unknown": [],
        "total": 1,
        "affected_count": 1,
        "unaffected_count": 0,
    }

    request["failure"]["value"] = "missing"
    response = client.post("/api/stress/failure", json=request)
    assert response.status_code == 422
    assert response.json()["detail"] == "failure does not match any node"
    assert response.headers["content-type"] == "application/problem+json"

    request["failure"]["value"] = " "
    assert client.post("/api/stress/failure", json=request).status_code == 422


@pytest.mark.parametrize("zones", [[""], ["zone-a", "  "]])
def test_api_rejects_blank_zones(zones: list[str]) -> None:
    client = TestClient(create_app())
    graph = Graph(nodes=[node("known", zones=["zone-a"])])
    data = graph.model_dump()
    data["nodes"][0]["zones"] = zones

    response = client.post(
        "/api/stress/failure",
        json={"graph": data, "failure": {"type": "zone", "value": "zone-a"}},
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "body.graph.nodes.0.zones"


def test_large_graph_finishes_under_one_second() -> None:
    nodes = [node(f"n{i:04}") for i in range(2000)]
    connections = [
        edge(f"n{i:04}", f"n{(i + offset) % 2000:04}")
        for i in range(2000)
        for offset in range(1, 3)
    ]
    graph = Graph(nodes=nodes, connections=connections)
    start = perf_counter()
    result = analyze_failure(graph, Failure(type="node", value="n0000"))
    elapsed = perf_counter() - start

    assert result.affected_count == 2000
    assert elapsed < 1


def test_azure_region_failure_ignores_capitals_and_spaces() -> None:
    graph = Graph(
        nodes=[
            node("storage", provider="azure", region="West Europe"),
            node("vm", provider="azure", region="westeurope"),
            node("other", provider="azure", region="North Europe"),
        ]
    )
    result = analyze_failure(graph, Failure(type="region", value="westeurope"))

    assert [effect.node_id for effect in result.affected] == ["storage", "vm"]
    assert result.unknown == []
    assert result.unaffected_count == 1


def test_similar_region_names_are_different_places() -> None:
    graph = Graph(
        nodes=[
            node("west", provider="azure", region="West US"),
            node("west2", provider="azure", region="westus2"),
        ]
    )
    result = analyze_failure(graph, Failure(type="region", value="westus"))

    assert [effect.node_id for effect in result.affected] == ["west"]
    assert result.unaffected_count == 1


@pytest.mark.parametrize(
    ("provider", "region", "zone", "other"),
    [
        ("gcp", "europe-west4", "europe-west4-a", "europe-west3-a"),
        ("aws", "us-east-1", "us-east-1a", "us-east-2a"),
    ],
)
def test_region_failure_includes_zones_in_that_region(
    provider: Provider, region: str, zone: str, other: str
) -> None:
    graph = Graph(
        nodes=[
            node("regional", provider=provider, region=region),
            node("zonal", provider=provider, region=zone.upper()),
            node("elsewhere", provider=provider, region=other),
        ]
    )
    result = analyze_failure(graph, Failure(type="region", value=region))

    assert [effect.node_id for effect in result.affected] == ["regional", "zonal"]
    assert result.unaffected_count == 1


@pytest.mark.parametrize(
    ("provider", "region", "zone", "other_zone"),
    [
        ("gcp", "europe-west4", "europe-west4-a", "europe-west4-b"),
        ("aws", "us-east-1", "us-east-1a", "us-east-1b"),
    ],
)
def test_zone_failure_does_not_affect_the_whole_region(
    provider: Provider, region: str, zone: str, other_zone: str
) -> None:
    graph = Graph(
        nodes=[
            node("regional", provider=provider, region=region),
            node("zonal", provider=provider, region=zone),
            node("other-zone", provider=provider, region=other_zone),
        ]
    )

    region_result = analyze_failure(graph, Failure(type="region", value=zone))
    zone_result = analyze_failure(graph, Failure(type="zone", value=zone))

    for result in (region_result, zone_result):
        assert [effect.node_id for effect in result.affected] == ["zonal"]
    assert region_result.unaffected_count == 2
    assert zone_result.unknown == ["regional"]


@pytest.mark.parametrize("region", ["EU", "US", "asia", "eur4", "nam4"])
def test_google_multi_region_is_unknown(region: str) -> None:
    graph = Graph(
        nodes=[
            node("multi", provider="gcp", region=region),
            node("single", provider="gcp", region="europe-west4"),
        ]
    )
    result = analyze_failure(graph, Failure(type="region", value="europe-west4"))

    assert [effect.node_id for effect in result.affected] == ["single"]
    assert result.unknown == ["multi"]
    with pytest.raises(ValueError, match="does not match any node"):
        analyze_failure(graph, Failure(type="region", value=region))


def test_region_failure_across_mixed_clouds() -> None:
    graph = Graph(
        nodes=[
            node("azure-storage", provider="azure", region="West Europe"),
            node("gcp-bucket", provider="gcp", region="europe-west4-a"),
            node("aws-queue", provider="aws", region="eu-west-1a"),
            node("gcp-eu", provider="gcp", region="EU"),
            node("no-location", provider="azure"),
        ],
        connections=[edge("aws-queue", "azure-storage")],
    )

    azure = analyze_failure(graph, Failure(type="region", value="West Europe"))
    assert [effect.node_id for effect in azure.affected] == ["aws-queue", "azure-storage"]
    assert azure.unknown == ["gcp-eu", "no-location"]
    assert azure.unaffected_count == 1

    gcp = analyze_failure(graph, Failure(type="region", value="europe-west4"))
    assert [effect.node_id for effect in gcp.affected] == ["gcp-bucket"]

    aws = analyze_failure(graph, Failure(type="region", value="eu-west-1"))
    assert [effect.node_id for effect in aws.affected] == ["aws-queue"]


def test_region_failure_keeps_the_written_location() -> None:
    graph = Graph(nodes=[node("storage", provider="azure", region="West Europe")])
    analyze_failure(graph, Failure(type="region", value="westeurope"))

    assert graph.nodes[0].region == "West Europe"


def test_zone_failure_ignores_capitals_and_spaces_in_zones() -> None:
    graph = Graph(
        nodes=[
            node("lost", zones=["US-EAST-1A"]),
            node("duplicate", zones=["us-east-1a", " US-East-1A "]),
            node("partial", zones=["us-east-1a ", "us-east-1b"]),
            node("safe", zones=["us-east-1b"]),
        ]
    )
    result = analyze_failure(graph, Failure(type="zone", value="Us-East-1a"))

    assert [(effect.node_id, effect.status) for effect in result.affected] == [
        ("duplicate", "failed"),
        ("lost", "failed"),
        ("partial", "degraded"),
    ]
    assert result.unaffected_count == 1
    assert graph.nodes[0].zones == ["US-EAST-1A"]


def test_an_azure_zone_is_a_number_in_a_region() -> None:
    west = node("vm", provider="azure", region="West Europe", zones=["1"])
    other = node("other", provider="azure", region="westeurope", zones=["2"])
    east = node("east", provider="azure", region="eastus", zones=["1"])
    zone = Failure(type="zone", value="1")

    alone = analyze_failure(Graph(nodes=[west, other]), zone)
    assert [effect.node_id for effect in alone.affected] == ["vm"]

    both = Graph(nodes=[west, other, east])
    with pytest.raises(ValueError, match="Azure zone failures require a region"):
        analyze_failure(both, zone)
    named = analyze_failure(both, Failure(type="zone", value="1", region="East US"))
    assert [effect.node_id for effect in named.affected] == ["east"]
    assert named.unknown == []

    nowhere = west.model_copy(update={"id": "nowhere", "region": None})
    with pytest.raises(ValueError, match="Azure zone failures require a region"):
        analyze_failure(Graph(nodes=[west, nowhere]), zone)
    named = analyze_failure(
        Graph(nodes=[west, nowhere]), Failure(type="zone", value="1", region="westeurope")
    )
    assert named.unknown == ["nowhere"]


def test_the_way_to_a_part_that_lost_all_receivers_is_the_shortest() -> None:
    graph = Graph(
        nodes=[
            node("lb").model_copy(update={"kind": "aws_lb"}),
            node("near"),
            node("far"),
            node("config"),
        ],
        connections=[
            link("lb", "sends_to", "near"),
            link("lb", "sends_to", "far"),
            link("far", "needs", "config"),
        ],
    )
    for name in ("near", "config"):
        graph.nodes[[n.id for n in graph.nodes].index(name)].zones = ["us-east-1a"]
    found = effects(graph, Failure(type="zone", value="us-east-1a"))
    assert ("lb", "failed", ["near", "lb"]) in found


def test_an_azure_storage_account_keeps_its_files() -> None:
    graph = Graph(
        nodes=[
            node("files", provider="azure").model_copy(update={"kind": "azurerm_storage_account"}),
            node("reader"),
        ],
        connections=[link("files", "sends_to", "reader")],
    )
    result = analyze_failure(graph, Failure(type="node", value="reader"))
    assert [effect.node_id for effect in result.affected] == ["reader"]


def link(source: str, kind: LinkKind, target: str) -> Connection:
    return edge(source, target).model_copy(
        update={"id": f"{source}-{kind}->{target}", "kind": kind}
    )


def effects(graph: Graph, failure: Failure) -> list[tuple[str, str, list[str]]]:
    result = analyze_failure(graph, failure)
    return [(item.node_id, item.status, item.path) for item in result.affected]


def test_unreachable_follows_requests_from_the_failed_part() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["front", "listener", "group", "app", "db", "worker"]],
        connections=[
            link("front", "sends_to", "listener"),
            link("listener", "sends_to", "group"),
            link("group", "sends_to", "app"),
            link("app", "needs", "db"),
            link("worker", "needs", "app"),
        ],
    )
    result = analyze_failure(graph, Failure(type="node", value="listener"))

    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("app", "unreachable", ["listener", "group", "app"]),
        ("front", "failed", ["listener", "front"]),
        ("group", "unreachable", ["listener", "group"]),
        ("listener", "failed", ["listener"]),
    ]
    assert (result.affected_count, result.unaffected_count) == (4, 2)


def test_load_balancer_fails_only_when_all_targets_fail() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["front", "blue", "green", "caller"]],
        connections=[
            link("front", "sends_to", "blue"),
            link("front", "sends_to", "green"),
            link("caller", "needs", "front"),
        ],
    )
    assert effects(graph, Failure(type="node", value="blue")) == [
        ("blue", "failed", ["blue"]),
        ("caller", "degraded", ["blue", "front", "caller"]),
        ("front", "degraded", ["blue", "front"]),
    ]
    both = graph.model_copy(
        update={"connections": [*graph.connections, link("blue", "needs", "green")]}
    )
    assert effects(both, Failure(type="node", value="green")) == [
        ("blue", "failed", ["green", "blue"]),
        ("caller", "failed", ["green", "front", "caller"]),
        ("front", "failed", ["green", "front"]),
        ("green", "failed", ["green"]),
    ]


def test_placement_fails_only_when_all_places_of_one_type_fail() -> None:
    def part(node_id: str, kind: str) -> Node:
        return node(node_id).model_copy(update={"kind": kind})

    graph = Graph(
        nodes=[
            part("net", "aws_vpc"),
            part("a", "aws_subnet"),
            part("b", "aws_subnet"),
            part("vm", "aws_instance"),
        ],
        connections=[
            link("vm", "placed_in", "net"),
            link("vm", "placed_in", "a"),
            link("vm", "placed_in", "b"),
        ],
    )
    assert effects(graph, Failure(type="node", value="a")) == [
        ("a", "failed", ["a"]),
        ("vm", "degraded", ["a", "vm"]),
    ]
    assert effects(graph, Failure(type="node", value="net")) == [
        ("net", "failed", ["net"]),
        ("vm", "failed", ["net", "vm"]),
    ]


def test_link_of_unknown_meaning_is_never_counted_as_unaffected() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["suffix", "archive", "app", "other", "sure"]],
        connections=[
            link("archive", "unknown", "suffix"),
            link("app", "needs", "archive"),
            link("sure", "unknown", "suffix"),
            link("sure", "needs", "suffix"),
        ],
    )
    result = analyze_failure(graph, Failure(type="node", value="suffix"))

    assert [(item.node_id, item.status) for item in result.affected] == [
        ("suffix", "failed"),
        ("sure", "failed"),
    ]
    assert result.unknown == ["app", "archive"]
    assert result.unaffected_count == 1


def test_circles_end_and_requests_inside_a_cut_circle_cannot_reach() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["entry", "a", "b", "c", "d"]],
        connections=[
            link("entry", "sends_to", "a"),
            link("a", "sends_to", "b"),
            link("b", "sends_to", "a"),
            link("c", "sends_to", "d"),
            link("d", "sends_to", "c"),
            link("c", "needs", "d"),
        ],
    )
    assert effects(graph, Failure(type="node", value="entry")) == [
        ("a", "unreachable", ["entry", "a"]),
        ("b", "unreachable", ["entry", "a", "b"]),
        ("entry", "failed", ["entry"]),
    ]
    # A circle with a sender of its own keeps a way in.
    alive = graph.model_copy(
        update={
            "nodes": [*graph.nodes, node("other")],
            "connections": [*graph.connections, link("other", "sends_to", "b")],
        }
    )
    assert effects(alive, Failure(type="node", value="entry")) == [
        ("a", "degraded", ["entry", "a"]),
        ("entry", "failed", ["entry"]),
    ]


@pytest.mark.parametrize("seed", range(5))
def test_result_does_not_depend_on_order_with_kinds(seed: int) -> None:
    rng = Random(seed)  # noqa: S311 - a repeatable shuffle, not a secret
    names = [f"n{i:02}" for i in range(30)]
    kinds: list[LinkKind] = ["needs", "sends_to", "placed_in", "unknown"]
    connections = list(
        {(rng.choice(names), rng.choice(kinds), rng.choice(names)): None for _ in range(80)}
    )
    graph = Graph(
        nodes=[node(name, zones=[rng.choice(["za", "zb"])]) for name in names],
        connections=[
            link(s, k, t).model_copy(update={"id": f"{s}-{k}-{t}"}) for s, k, t in connections
        ],
    )
    for failure in (Failure(type="node", value="n00"), Failure(type="zone", value="za")):
        expected = analyze_failure(graph, failure)
        for _ in range(5):
            shuffled = Graph(
                nodes=rng.sample(graph.nodes, len(graph.nodes)),
                connections=rng.sample(graph.connections, len(graph.connections)),
            )
            assert analyze_failure(shuffled, failure) == expected
        for item in expected.affected:
            assert item.path[-1] == item.node_id


def test_large_graph_with_every_kind_finishes_quickly() -> None:
    kinds: list[LinkKind] = ["needs", "sends_to", "placed_in", "unknown"]
    nodes = [node(f"n{i:04}") for i in range(2000)]
    connections = [
        link(f"n{i:04}", kinds[(i + j) % 4], f"n{(i * 7 + j * 13 + 1) % 2000:04}").model_copy(
            update={"id": f"{i}-{j}"}
        )
        for i in range(2000)
        for j in range(3)
    ][:5000]
    graph = Graph(nodes=nodes, connections=connections)
    start = perf_counter()
    for value in ("n0000", "n0001", "n1999"):
        analyze_failure(graph, Failure(type="node", value=value))
    assert perf_counter() - start < 5


def test_paths_behind_a_failed_sender_begin_at_that_sender() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["cert", "front", "app", "inner", "other"]],
        connections=[
            link("front", "needs", "cert"),
            link("front", "sends_to", "app"),
            link("app", "sends_to", "inner"),
            link("other", "sends_to", "inner"),
        ],
    )
    assert effects(graph, Failure(type="node", value="cert")) == [
        ("app", "unreachable", ["front", "app"]),
        ("cert", "failed", ["cert"]),
        ("front", "failed", ["cert", "front"]),
        ("inner", "degraded", ["front", "app", "inner"]),
    ]


def test_a_part_that_lost_one_way_in_still_works_for_what_relies_on_it() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["public", "internal", "app", "worker", "opaque"]],
        connections=[
            link("public", "sends_to", "app"),
            link("internal", "sends_to", "app"),
            link("worker", "needs", "app"),
            link("opaque", "unknown", "app"),
        ],
    )
    result = analyze_failure(graph, Failure(type="node", value="public"))

    assert [(item.node_id, item.status, item.path) for item in result.affected] == [
        ("app", "degraded", ["public", "app"]),
        ("public", "failed", ["public"]),
    ]
    assert result.unknown == []
    assert result.unaffected_count == 3


def test_a_link_of_unknown_meaning_to_an_unreachable_part_is_not_uncertain() -> None:
    graph = Graph(
        nodes=[node(name) for name in ["front", "app", "opaque"]],
        connections=[link("front", "sends_to", "app"), link("opaque", "unknown", "app")],
    )
    result = analyze_failure(graph, Failure(type="node", value="front"))

    assert [(item.node_id, item.status) for item in result.affected] == [
        ("app", "unreachable"),
        ("front", "failed"),
    ]
    assert result.unknown == []
