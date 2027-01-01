from typing import Any

from pydantic import ValidationError

from archmorph.capture_model import (
    CaptureInputError,
    DescriptionRequest,
    DiagramRequest,
    read_description,
    read_diagram,
)
from archmorph.compromise import CompromiseRequest, analyze_compromise
from archmorph.design import DesignRequest, make_design
from archmorph.promises import PromiseRequest, check_promises
from archmorph.traffic import TrafficRequest, analyze_traffic

EXAMPLE_GRAPH = {
    "nodes": [
        {
            "id": "app",
            "name": "Application",
            "kind": "aws_instance",
            "provider": "aws",
            "evidence": {"source": "description", "status": "stated"},
        }
    ],
    "connections": [],
}

FEATURES: dict[str, tuple[str, dict[str, Any]]] = {
    "test_compromise": (
        "Use when calculating an attacker's reach through graph dependencies. "
        "Do not use for penetration testing or exploit attempts.",
        {"graph": EXAMPLE_GRAPH, "node_id": "app"},
    ),
    "test_traffic": (
        "Use when calculating the impact of traffic growth on a graph. "
        "Do not use as a capacity guarantee.",
        {"graph": EXAMPLE_GRAPH, "node_id": "app", "multiplier": 2},
    ),
    "check_promises": (
        "Use when checking what must always be true for a graph: never_reaches, "
        "only_with_approval, never_carries_out or keeps_working. Each answer is holds, broken "
        "with the shortest way, or cannot_tell with the missing fact. targets, data and exits "
        'can be {"mark": "sensitive"}, {"mark": "open_to_outsiders"} or {"mark": "way_out"}: '
        "every part with that mark. "
        "Do not use for permissions or network rules, which are not checked.",
        {
            "graph": EXAMPLE_GRAPH,
            "promises": [
                {
                    "id": "up",
                    "kind": "keeps_working",
                    "parts": ["app"],
                    "loss": {"type": "node", "value": "app"},
                }
            ],
        },
    ),
    "capture_diagram": (
        "Use when reading a diagram into a graph. This uses an AI model; check the result. "
        "Do not use for Terraform files.",
        {"name": "architecture.png", "data": "iVBORw0KGgo="},
    ),
    "capture_description": (
        "Use when reading a description into a graph. This uses an AI model; check the result. "
        "Do not use for Terraform files.",
        {"text": "An application calls a database."},
    ),
    "design_system": (
        "Use when proposing a new system from a wish, or changing a proposed design with change "
        "and current. This uses an AI model and takes up to a minute; check the result with the "
        "people who will build it. Do not use to read a system that exists.",
        {"text": "An agent platform on Azure that reaches our data centre."},
    ),
}


def run_feature(skill: str, data: object) -> dict[str, Any]:
    try:
        return _run_feature(skill, data)
    except ValidationError, CaptureInputError:
        raise
    except ValueError as exc:
        if (
            skill == "test_compromise"
            and str(exc) == "node_id does not match any node in the graph."
        ):
            raise
        if skill == "check_promises":
            raise
        if skill == "test_traffic" and str(exc) in {
            "node_id does not match any node",
            "multiplier must be greater than 1 and at most 1000",
        }:
            raise
        raise RuntimeError("Feature failed") from None


def _run_feature(skill: str, data: object) -> dict[str, Any]:
    if skill == "test_compromise":
        request = CompromiseRequest.model_validate(data)
        result = analyze_compromise(request.graph, request.node_id)
        return result.model_dump(mode="json")
    if skill == "test_traffic":
        traffic = TrafficRequest.model_validate(data)
        result_traffic = analyze_traffic(traffic.graph, traffic.node_id, traffic.multiplier)
        return result_traffic.model_dump(mode="json")
    if skill == "check_promises":
        promises = PromiseRequest.model_validate(data)
        return check_promises(promises.graph, promises.promises).model_dump(mode="json")
    if skill == "capture_diagram":
        output = read_diagram(DiagramRequest.model_validate(data))
    elif skill == "capture_description":
        output = read_description(DescriptionRequest.model_validate(data))
    elif skill == "design_system":
        output = make_design(DesignRequest.model_validate(data))
    else:
        raise KeyError(skill)
    return output


def summarize_feature(skill: str, output: dict[str, Any]) -> str:
    if skill == "test_compromise":
        sensitive = [
            item["node_id"] for item in output["reachable"] if item["sensitivity"] == "sensitive"
        ]
        details = ", ".join(sensitive[:10]) or "none"
        remaining = max(0, len(sensitive) - 10)
        return " ".join(
            [
                f"Reach includes {len(output['reachable'])} resources.",
                f"Sensitive resources: {details}.",
                *([f"{remaining} more sensitive resources."] if remaining else []),
                *output["limits"],
            ]
        )
    if skill == "test_traffic":
        priority = [
            item
            for item in output["affected"]
            if item["status"] in {"likely_bottleneck", "needs_configuration"}
        ]
        details = "; ".join(
            f"{item['node_id']} ({item['status'].replace('_', ' ')}): {item['note']}"
            for item in priority[:10]
        )
        remaining = max(0, len(priority) - 10)
        warnings = list(
            dict.fromkeys(
                item["buffer_warning"] for item in output["affected"] if item["buffer_warning"]
            )
        )
        return " ".join(
            [
                f"Traffic growth affects {len(output['affected'])} resources.",
                f"Priority resources: {details}." if details else "No priority resources.",
                *([f"{remaining} more priority resources."] if remaining else []),
                output["assumption"],
                *warnings,
            ]
        )
    if skill == "check_promises":
        return " ".join(
            f"{item['id']}: {item['answer'].replace('_', ' ')}"
            + (f" by {' -> '.join(item['ways'][0]['path'])}" if item["ways"] else "")
            + "".join(f" {missing['fact']}" for missing in item["missing"][:3])
            + "."
            + "".join(f" {limit}" for limit in item["relies_on"])
            for item in output["answers"]
        )
    if skill == "design_system":
        notes = output["design"]
        return " ".join(
            [
                f"Proposed design with {len(output['nodes'])} parts: {notes['title']}.",
                notes["summary"],
                "An AI model made it; check the result.",
                *output["warnings"],
                *(
                    f"Open question: {q['question']} Now: {q['chosen']}."
                    for q in notes["questions"]
                ),
            ]
        )
    return " ".join(
        [
            f"AI reading found {len(output['nodes'])} resources; check the result.",
            *output["warnings"],
        ]
    )
