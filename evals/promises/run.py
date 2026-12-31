"""Compare the independent promises answers with the product's REST endpoint."""

import argparse
import logging
import random
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

from fastapi.testclient import TestClient
from solver import REGIONS, Record, agrees, load, parts, solve

ENDPOINT = "/api/promises/check"
RANDOM_SYSTEMS = 1000
SEEDS = {"aws": 159_001, "azure": 159_002, "gcp": 159_003}
ZONES = {
    "aws": ("us-east-1a", "us-east-1b"),
    "azure": ("1", "2"),
    "gcp": ("us-central1-a", "us-central1-b"),
}
QUEUE = {
    "aws": "aws_sqs_queue",
    "azure": "azurerm_servicebus_queue",
    "gcp": "google_pubsub_topic",
}
BALANCER = {"aws": "aws_lb", "azure": "azurerm_lb", "gcp": "google_compute_forwarding_rule"}


def random_cases() -> Iterator[Record]:
    generators = {cloud: random.Random(seed) for cloud, seed in SEEDS.items()}  # noqa: S311 - test data
    for number in range(RANDOM_SYSTEMS):
        cloud = tuple(SEEDS)[number % len(SEEDS)]
        rng = generators[cloud]
        zones = ZONES[cloud]
        ids = [f"n{i}" for i in range(rng.randint(4, 9))]
        nodes = {}
        for node in ids:
            fields = {"zones": rng.choice([[], [zones[0]], [zones[1]], list(zones)])}
            special = rng.choice([None, None, None, QUEUE[cloud], BALANCER[cloud]])
            if special:
                fields["kind"] = special
            if rng.randrange(5) == 0:
                fields["region"] = None
            nodes[node] = fields
        links = [
            [a, rng.choices(("needs", "sends_to", "placed_in", "unknown"), (4, 4, 1, 2))[0], b]
            for a in ids
            for b in ids
            if a != b and rng.random() < 0.25
        ]
        failure = rng.choice(
            [
                {"type": "node", "value": rng.choice(ids)},
                {"type": "zone", "value": rng.choice(zones)},
                {"type": "region", "value": REGIONS[cloud]},
                {"type": "any_zone"},
            ]
        )
        source, target, gate, exit_part = rng.sample(ids, 4)
        promises = [
            {"kind": "never_reaches", "source": source, "target": target},
            {"kind": "only_with_approval", "source": source, "target": target, "approval": gate},
            {"kind": "never_carries_out", "source": source, "data": target, "exit": exit_part},
        ]
        case = {
            "name": f"{number} ({cloud}, seed {SEEDS[cloud]})",
            "cloud": cloud,
            "nodes": nodes,
            "links": links,
        }
        case["checks"] = [
            {"promise": promise, "answers": solve(case, promise)}
            for promise in [
                promises[number % len(promises)],
                {"kind": "keeps_working", "target": target, "failure": failure},
                promises[(number + 1) % len(promises)],
            ]
        ]
        yield case


class RunnerError(Exception):
    pass


def post_check(client: TestClient, case: Record, promise: Record) -> Record:
    """Provisional wire adapter until a product contract is published."""
    evidence = {"source": "synthetic promises evaluation", "status": "stated"}
    graph = {
        "nodes": [{**node, "evidence": evidence} for node in parts(case).values()],
        "connections": [
            {
                "id": f"link:{i}",
                "source": a,
                "target": b,
                "kind": kind,
                "evidence": evidence,
                "kind_status": "stated",
            }
            for i, (a, kind, b) in enumerate(case["links"])
        ],
    }
    response = client.post(ENDPOINT, json={"graph": graph, "promise": promise})
    if response.status_code in {404, 405}:
        raise RunnerError(f"POST {ENDPOINT} is not available (HTTP {response.status_code}).")
    if response.status_code != 200:
        raise RunnerError(f"POST {ENDPOINT} returned HTTP {response.status_code}; no valid result.")
    try:
        result = response.json()
    except ValueError as exc:
        raise RunnerError(f"POST {ENDPOINT} did not return JSON.") from exc
    if not isinstance(result, dict) or result.get("status") not in (
        "holds",
        "broken",
        "cannot_tell",
    ):
        raise RunnerError(f"POST {ENDPOINT} returned no recognized promise verdict.")
    return result


@dataclass
class Report:
    wrong_holds: list[str] = field(default_factory=list)
    other_errors: list[str] = field(default_factory=list)
    totals: Counter[str] = field(default_factory=Counter)
    correct: Counter[str] = field(default_factory=Counter)
    false_holds: Counter[str] = field(default_factory=Counter)

    def check(self, split: str, label: str, check: Record, actual: Record) -> None:
        self.totals[split] += 1
        expected = [check["answer"]] if "answer" in check else check["answers"]
        verdict = expected[0]["status"]
        matches = actual["status"] == verdict
        if matches and split != "random":
            matches = any(agrees(answer, actual, check["promise"]) for answer in expected)
        if matches:
            self.correct[split] += 1
        elif actual["status"] == "holds" and verdict != "holds":
            self.wrong_holds.append(f"{label}: expected {verdict}, got holds")
            self.false_holds[split] += 1
        else:
            reason = (
                "evidence did not match"
                if actual["status"] == verdict
                else f"expected {verdict}, got {actual['status']}"
            )
            self.other_errors.append(f"{label}: {reason}")

    def print(self) -> None:
        print(f'Wrong "holds": {len(self.wrong_holds)}')
        for message in self.wrong_holds:
            print(f"  {message}")
        print(f"Other disagreements: {len(self.other_errors)}")
        for message in self.other_errors:
            print(f"  {message}")
        for split, total in self.totals.items():
            print(f"{split}: {self.correct[split]}/{total} correct")

    def exam_passed(self) -> bool:
        return (
            self.totals["practice"] == 48
            and self.totals["exam"] == 24
            and self.correct["exam"] >= 22
            and not (self.false_holds["practice"] or self.false_holds["exam"])
        )


def run(client: TestClient, *, exam: bool) -> int:
    report = Report()
    try:
        for split in ("practice", "random", "exam") if exam else ("practice", "random"):
            cases = random_cases() if split == "random" else load(split)
            for number, case in enumerate(cases, 1):
                # Do not publish identifying held-out details in the report.
                name = str(number) if split == "exam" else case["name"]
                for i, check in enumerate(case["checks"], 1):
                    label = f"{split} {name}, promise {i}"
                    actual = post_check(client, case, check["promise"])
                    report.check(split, label, check, actual)
    except RunnerError as exc:
        report.print()
        print(f"Run incomplete: {exc}")
        return 1
    report.print()
    random_passed = report.correct["random"] == 3 * RANDOM_SYSTEMS
    if exam:
        passed = report.exam_passed()
        print(f"Exam gate: {'passed' if passed else 'not passed'}")
        return 0 if passed and random_passed else 1
    return 0 if report.correct["practice"] == 48 and random_passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exam", action="store_true", help="also run the held-out systems")
    args = parser.parse_args()
    from archmorph.app import create_app

    for logger in ("httpx", "httpx2"):
        logging.getLogger(logger).setLevel(logging.WARNING)
    return run(TestClient(create_app(), raise_server_exceptions=False), exam=args.exam)


if __name__ == "__main__":
    raise SystemExit(main())
