import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_sources

URL = "https://docs.aws.amazon.com/page.html"
CLAIM = {
    "claim": "The queue keeps messages for 14 days.",
    "quote": "The queue\u2019s maximum retention is 14 days.",
    "source": URL,
}


TEXT = ["Amazon SQS keeps messages for up to 14 days."]
PROOF = {"text": TEXT, "claims": [CLAIM]}


def catalog(sources: list[str], text: list[str] = TEXT) -> dict:
    comparison = {"clouds": ["aws", "azure"], "differences": text, "sources": sources}
    return {
        "capabilities": [{"name": "queue", "comparisons": [comparison]}],
        "databases": {"mysql": {"comparisons": []}, "engines": [{"id": "mysql"}]},
    }


def test_real_catalog_and_evidence_belong_together() -> None:
    real = json.loads(check_sources.CATALOG.read_text())
    evidence = json.loads(check_sources.EVIDENCE.read_text())
    patterns = json.loads(check_sources.PATTERNS.read_text())
    assert check_sources.mismatches(real, evidence, patterns) == []


def test_complete_evidence_has_no_problem() -> None:
    assert check_sources.mismatches(catalog([URL]), {"queue aws-azure": PROOF}) == []


@pytest.mark.parametrize(
    ("sources", "evidence", "problem"),
    [
        ([], {}, "no evidence"),
        (
            [URL, "https://docs.aws.amazon.com/other"],
            {"queue aws-azure": PROOF},
            "differ",
        ),
        (
            [URL],
            {"queue aws-azure": PROOF, "gone aws-gcp": PROOF},
            "not in the catalog",
        ),
        (
            [URL],
            {
                "queue aws-azure": {
                    "text": TEXT,
                    "claims": [CLAIM | {"quote": "14 days"}],
                }
            },
            "too short",
        ),
        (
            ["https://blog.example.com/aws"],
            {
                "queue aws-azure": {
                    "text": TEXT,
                    "claims": [CLAIM | {"source": "https://blog.example.com/aws"}],
                }
            },
            "not a vendor page",
        ),
    ],
)
def test_a_comparison_without_good_evidence_is_found(
    sources: list[str], evidence: dict, problem: str
) -> None:
    assert any(
        problem in item for item in check_sources.mismatches(catalog(sources), evidence)
    )


def test_a_fact_cannot_change_without_its_proof() -> None:
    changed = ["Amazon SQS keeps messages for up to 140 days."]
    problems = check_sources.mismatches(
        catalog([URL], changed), {"queue aws-azure": PROOF}
    )
    assert problems == [
        "queue aws-azure: no quote has the number 140",
        "queue aws-azure: the text changed; check it again and update its evidence",
    ]


def test_an_engine_with_a_difference_needs_a_source() -> None:
    data = catalog([URL])
    data["databases"]["engines"][0]["difference"] = "Different in some way."
    problems = check_sources.mismatches(data, {"queue aws-azure": PROOF})
    assert "engine mysql: no evidence" in problems


def test_a_sentence_is_found_whatever_the_layout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = (
        "<p>The <code>queue</code>'s maximum\n  <b>retention</b> is&nbsp;14 days.</p>"
    )
    monkeypatch.setattr(check_sources, "fetch", lambda url: page)
    assert check_sources.outdated({"queue aws-azure": PROOF}) == []
    monkeypatch.setattr(check_sources, "fetch", lambda url: page.replace("14", "30"))
    [problem] = check_sources.outdated({"queue aws-azure": PROOF})
    assert "is no longer on" in problem


def test_a_page_that_does_not_open_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(url: str) -> str:
        raise ConnectionResetError

    monkeypatch.setattr(check_sources, "fetch", fail)
    assert len(check_sources.outdated({"a": PROOF, "b": PROOF})) == 2
