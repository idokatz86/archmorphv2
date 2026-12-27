"""Measure how well the real model reads diagrams and descriptions. It costs money, so CI
does not run it.

In server/, after `az login`, with ARCHMORPH_MODEL_ENDPOINT set:
uv run python ../evals/live/run.py [repeats] [case ...]
"""

import base64
import json
import sys
import time
from pathlib import Path
from typing import Any

from archmorph.app import create_app
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve().parent


def find(names: dict[str, str], node: dict[str, Any]) -> str | None:
    """The component whose name is in the node's name or evidence. The longest match wins."""
    for text in (node["name"], node["evidence"]["source"]):
        hits = [name for name in names if name.casefold() in text.casefold()]
        if hits:
            return names[max(hits, key=len)]
    return None


def score(answer: dict[str, Any], body: dict[str, Any]) -> tuple[dict[str, int], list[str]]:
    names = {name: name for name in answer["components"]}
    for name, others in answer.get("also_named", {}).items():
        names |= dict.fromkeys(others, name)
    found: dict[str, str] = {}
    problems = []
    for node in body["nodes"]:
        name = find(names, node)
        if name is None or name in found.values():
            problems.append(f"invented component: {node['name']} ({node['kind']})")
            continue
        found[node["id"]] = name
        if node["kind"] != answer["components"][name]:
            problems.append(f"{name}: expected {answer['components'][name]}, got {node['kind']}")
    problems += [
        f"missed component: {name}" for name in answer["components"] if name not in found.values()
    ]
    expected = {tuple(pair) for pair in answer["connections"]}
    actual = {(found.get(c["source"]), found.get(c["target"])) for c in body["connections"]}
    repeated = len(body["connections"]) - len(actual)
    if repeated:
        problems.append(f"the same connection appears again: {repeated}")
    problems += [f"missed connection: {a} -> {b}" for a, b in sorted(expected - actual)]
    problems += [f"invented connection: {a} -> {b}" for a, b in sorted(actual - expected, key=str)]
    kinds = [
        answer["components"][found[node["id"]]] == node["kind"]
        for node in body["nodes"]
        if node["id"] in found
    ]
    return {
        "expected": len(answer["components"]) + len(expected),
        "right": sum(kinds) + len(expected & actual),
        "invented": len(body["nodes"]) - len(found) + len(actual - expected) + repeated,
    }, problems


def main() -> int:
    repeats = max(1, int(sys.argv[1])) if len(sys.argv) > 1 else 1
    answers = json.loads((HERE / "answers.json").read_text())
    files = {path.stem: path for path in (HERE / "cases").iterdir()}
    if files.keys() != answers.keys():
        print(f"Cases and answers differ: {sorted(files.keys() ^ answers.keys())}")
        return 1
    client = TestClient(create_app())
    total = {"expected": 0, "right": 0, "invented": 0}
    perfect = runs = 0
    for name in sys.argv[2:] or sorted(answers):
        path, answer = files[name], answers[name]
        for _ in range(repeats):
            started = time.monotonic()
            if path.suffix == ".txt":
                route, body = "description", {"text": path.read_text()}
            else:
                data = base64.b64encode(path.read_bytes()).decode()
                route, body = "diagram", {"name": path.name, "data": data}
            response = client.post(f"/api/capture/{route}", json=body)
            seconds = time.monotonic() - started
            if response.status_code == 200:
                result, problems = score(answer, response.json())
            elif response.status_code == 422 and not answer["components"]:
                result, problems = {"expected": 0, "right": 0, "invented": 0}, []
            else:
                size = len(answer["components"]) + len(answer["connections"])
                result = {"expected": size, "right": 0, "invented": 0}
                problems = [f"{response.status_code} {response.text[:300]}"]
            for key, value in result.items():
                total[key] += value
            runs += 1
            perfect += not problems
            print(f"{'FAIL' if problems else 'ok  '} {name} {seconds:.1f}s")
            for problem in problems:
                print(f"     {problem}")
    print(f"\n{perfect} of {runs} runs perfect")
    print(f"{total['right']} of {total['expected']} facts right, {total['invented']} invented")
    return 0 if perfect == runs else 1


if __name__ == "__main__":
    sys.exit(main())
