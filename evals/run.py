"""Check Archmorph against the held-out cases. Run in server/: uv run python ../evals/run.py"""

import json
import logging
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from random_failures import random_cases

from archmorph.app import create_app

HERE = Path(__file__).resolve().parent
EDGE = ("source", "target")
RANDOM_SYSTEMS = 1000


def graph_of(body: dict[str, Any]) -> dict[str, Any]:
    return {key: body[key] for key in ("nodes", "connections")}


def compare(label: str, expected: set[Any], actual: set[Any]) -> list[str]:
    problems = [f"{label}: missing {item}" for item in sorted(expected - actual, key=str)]
    return problems + [f"{label}: unexpected {item}" for item in sorted(actual - expected, key=str)]


def run_case(client: TestClient, name: str) -> list[str]:
    answer = json.loads((HERE / "answers" / f"{name}.json").read_text())
    files = {path.name: path.read_text() for path in sorted((HERE / "cases" / name).glob("*.tf"))}

    response = client.post("/api/capture/terraform", json={"files": files})
    if response.status_code != 200:
        return [f"capture: {response.status_code} {response.text}"]
    body = response.json()
    nodes = {node["id"]: node for node in body["nodes"]}
    edges = {tuple(c[key] for key in EDGE) for c in body["connections"]}
    problems = compare(
        "nodes", set(answer["nodes"].items()), {(i, n["kind"]) for i, n in nodes.items()}
    )
    problems += compare("connections", {tuple(edge) for edge in answer["connections"]}, edges)
    if len(edges) != len(body["connections"]):
        problems.append("connections: the same connection appears twice")
    for field, key in (("provider", "providers"), ("region", "regions")):
        actual = {(i, n[field]) for i, n in nodes.items()}
        problems += compare(key, set(answer[key].items()), actual)
    warned = sorted(warning.split(": ")[0] for warning in body["warnings"])
    if warned != answer["warnings_at"]:
        problems.append(f"warnings: expected {answer['warnings_at']}, got {warned}")
    problems += check_evidence(answer, body)

    failure = {"type": "node", "value": answer["node_failure"]["fail"]}
    response = client.post(
        "/api/stress/failure", json={"graph": graph_of(body), "failure": failure}
    )
    if response.status_code != 200:
        return [*problems, f"stress: {response.status_code} {response.text}"]
    affected = {(e["node_id"], e["status"]) for e in response.json()["affected"]}
    expected = {(i, "failed") for i in answer["node_failure"]["failed"]}
    problems += compare("affected", expected, affected)

    response = client.post(
        "/api/morph/cloud",
        json={"graph": graph_of(body), "target_cloud": answer["morph"]["target"]},
    )
    if response.status_code != 200:
        return [*problems, f"morph: {response.status_code} {response.text}"]
    entries = response.json()["report"]["entries"]
    if sorted(e["node_id"] for e in entries) != sorted(nodes):
        problems.append("morph: the report must have one entry for each resource")
    unsupported = {e["node_id"] for e in entries if e["verdict"] == "unsupported"}
    return problems + compare("unsupported", set(answer["morph"]["unsupported"]), unsupported)


def check_evidence(answer: dict[str, Any], body: dict[str, Any]) -> list[str]:
    """Compare complete evidence maps instead of inferring them from short names."""
    expected_nodes = {node_id: evidence for node_id, evidence in answer["node_evidence"].items()}
    actual_nodes = {node["id"]: node["evidence"] for node in body["nodes"]}
    expected_connections = {
        f"{source}->{target}": evidence
        for (source, target), evidence in zip(
            answer["connections"], answer["connection_evidence"], strict=True
        )
    }
    actual_connections = {
        f"{connection['source']}->{connection['target']}": connection["evidence"]
        for connection in body["connections"]
    }
    expected_node_items = {
        (node_id, evidence["source"], evidence["status"])
        for node_id, evidence in expected_nodes.items()
    }
    actual_node_items = {
        (node_id, evidence["source"], evidence["status"])
        for node_id, evidence in actual_nodes.items()
    }
    expected_connection_items = {
        (connection, evidence["source"], evidence["status"])
        for connection, evidence in expected_connections.items()
    }
    actual_connection_items = {
        (connection, evidence["source"], evidence["status"])
        for connection, evidence in actual_connections.items()
    }
    problems = compare("node evidence", expected_node_items, actual_node_items)
    return problems + compare(
        "connection evidence", expected_connection_items, actual_connection_items
    )


def link_graph(case: dict[str, Any]) -> dict[str, Any]:
    """Write a small case as a full design."""
    evidence = {"source": "case", "status": "stated"}
    nodes = [
        {"id": i, "name": i, "provider": "aws", "evidence": evidence, **node}
        for i, node in case["nodes"].items()
    ]
    connections = []
    for source, kind, target in case["links"]:
        link = {"id": f"{source}->{target}", "source": source, "target": target}
        connections.append(link | {"evidence": evidence} | ({"kind": kind} if kind else {}))
    return {"nodes": nodes, "connections": connections}


def check_links(client: TestClient, group: str, case: Any) -> list[str]:
    if group == "terraform":
        text = (HERE / "links" / case["name"] / "main.tf").read_text()
        body = client.post("/api/capture/terraform", json={"files": {"main.tf": text}}).json()
        if "connections" not in body:
            return [f"capture: {body}"]
        found = {(c["source"], c.get("kind"), c["target"]) for c in body["connections"]}
        return compare("links", {tuple(link) for link in case["links"]}, found)

    request: dict[str, Any] = {"graph": link_graph(case)}
    if group == "failure":
        request["failure"] = case["fail"]
    else:
        request["node_id"] = case["start"]
    if group == "traffic":
        request["multiplier"] = 3.0
    response = client.post(f"/api/stress/{group}", json=request)
    if response.status_code != 200:
        return [f"{response.status_code} {response.text[:200]}"]
    body = response.json()
    if group == "failure":
        affected = {(e["node_id"], e["status"]) for e in body["affected"]}
        problems = compare("affected", set(case["affected"].items()), affected)
        return problems + compare("unknown", set(case["unknown"]), set(body["unknown"]))
    reached = {e["node_id"] for e in body["reachable" if group == "compromise" else "affected"]}
    problems = compare("reached", set(case["reached"]), reached)
    return problems + compare("possible", set(case["possible"]), set(body.get("possible", [])))


def run_links(client: TestClient) -> bool:
    """Check what links mean. The groups under "pending" are not built yet and may be wrong."""
    expected = json.loads((HERE / "links" / "expected.json").read_text())
    failed = False
    for group in ("failure", "compromise", "traffic", "terraform"):
        cases = expected[group]
        if group == "terraform":
            cases = [{"name": name, "links": links} for name, links in cases.items()]
        pending = group in expected["pending"]
        wrong = {c["name"]: p for c in cases if (p := check_links(client, group, c))}
        state = "ok  " if not wrong else "todo" if pending else "FAIL"
        print(f"{state} links, {group}: {len(cases) - len(wrong)} of {len(cases)} right")
        for name, problems in wrong.items():
            for problem in problems:
                print(f"     {name}: {problem}")
        failed = failed or (bool(wrong) and not pending)
    cases = random_cases(RANDOM_SYSTEMS)
    wrong = {c["name"]: p for c in cases if (p := check_links(client, "failure", c))}
    state = "FAIL" if wrong else "ok  "
    print(f"{state} random failures: {len(cases) - len(wrong)} of {len(cases)} right")
    for name, problems in list(wrong.items())[:3]:
        print(f"     {name}: {problems}")
    return failed or bool(wrong)


def main() -> int:
    client = TestClient(create_app())
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    names = sorted(path.stem for path in (HERE / "answers").glob("*.json"))
    cases = sorted(path.name for path in (HERE / "cases").iterdir() if path.is_dir())
    failed = not names or names != cases
    if names != cases:
        print(f"FAIL every case needs an answer: cases {cases}, answers {names}")
    for name in sorted({*names} & {*cases}):
        problems = run_case(client, name)
        print(f"{'FAIL' if problems else 'ok  '} {name}")
        for problem in problems:
            print(f"     {problem}")
        failed = failed or bool(problems)
    failed = run_links(client) or failed
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
