"""Check Archmorph against the held-out cases. Run in server/: uv run python ../evals/run.py"""

import json
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from archmorph.app import create_app

HERE = Path(__file__).resolve().parent
EDGE = ("source", "target")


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
    for field, key in (("provider", "providers"), ("region", "regions")):
        for node_id, expected in answer[key].items():
            actual = nodes.get(node_id, {}).get(field)
            if actual != expected:
                problems.append(f"{field} of {node_id}: expected {expected}, got {actual}")
    if len(body["warnings"]) < answer.get("min_warnings", 0):
        problems.append(f"warnings: expected at least {answer['min_warnings']}")
    problems += check_evidence(files, body)

    failure = {"type": "node", "value": answer["node_failure"]["fail"]}
    response = client.post(
        "/api/stress/failure", json={"graph": graph_of(body), "failure": failure}
    )
    if response.status_code != 200:
        return [*problems, f"stress: {response.status_code} {response.text}"]
    failed = {e["node_id"] for e in response.json()["affected"] if e["status"] == "failed"}
    problems += compare("failed", set(answer["node_failure"]["failed"]), failed)

    response = client.post(
        "/api/morph/cloud",
        json={"graph": graph_of(body), "target_cloud": answer["morph"]["target"]},
    )
    if response.status_code != 200:
        return [*problems, f"morph: {response.status_code} {response.text}"]
    entries = response.json()["report"]["entries"]
    unsupported = {e["node_id"] for e in entries if e["verdict"] == "unsupported"}
    return problems + compare("unsupported", set(answer["morph"]["unsupported"]), unsupported)


def check_evidence(files: dict[str, str], body: dict[str, Any]) -> list[str]:
    """The cited line must really mention the resource."""
    problems = []
    for item in [*body["nodes"], *body["connections"]]:
        file, _, line = item["evidence"]["source"].rpartition(":")
        name = (item.get("target") or item["id"]).rsplit(".", 1)[-1]
        if name not in files[file].splitlines()[int(line) - 1]:
            problems.append(f"evidence of {item['id']}: {file}:{line} does not mention {name}")
    return problems


def main() -> int:
    client = TestClient(create_app())
    names = sorted(path.stem for path in (HERE / "answers").glob("*.json"))
    failed = not names
    for name in names:
        problems = run_case(client, name)
        print(f"{'FAIL' if problems else 'ok  '} {name}")
        for problem in problems:
            print(f"     {problem}")
        failed = failed or bool(problems)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
