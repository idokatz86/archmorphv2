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


def catalog(sources: list[str]) -> dict:
    comparison = {"clouds": ["aws", "azure"], "sources": sources}
    return {
        "capabilities": [{"name": "queue", "comparisons": [comparison]}],
        "databases": {"mysql": {"comparisons": []}, "engines": [{"id": "mysql"}]},
    }


def test_real_catalog_and_evidence_belong_together() -> None:
    real = json.loads(check_sources.CATALOG.read_text())
    assert check_sources.mismatches(real, json.loads(check_sources.EVIDENCE.read_text())) == []


@pytest.mark.parametrize(
    ("sources", "evidence", "problem"),
    [
        ([], {}, "no evidence"),
        ([URL, "https://docs.aws.amazon.com/other"], {"queue aws-azure": [CLAIM]}, "differ"),
        ([URL], {"queue aws-azure": [CLAIM], "gone aws-gcp": [CLAIM]}, "not in the catalog"),
        ([URL], {"queue aws-azure": [CLAIM | {"quote": "14 days"}]}, "too short"),
        (
            ["https://blog.example.com/aws"],
            {"queue aws-azure": [CLAIM | {"source": "https://blog.example.com/aws"}]},
            "not a vendor page",
        ),
    ],
)
def test_a_comparison_without_good_evidence_is_found(
    sources: list[str], evidence: dict, problem: str
) -> None:
    assert any(problem in item for item in check_sources.mismatches(catalog(sources), evidence))


def test_a_sentence_is_found_whatever_the_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    page = "<p>The <code>queue</code>'s maximum\n  <b>retention</b> is&nbsp;14 days.</p>"
    monkeypatch.setattr(check_sources, "fetch", lambda url: page)
    assert check_sources.outdated({"queue aws-azure": [CLAIM]}) == []
    monkeypatch.setattr(check_sources, "fetch", lambda url: page.replace("14", "30"))
    [problem] = check_sources.outdated({"queue aws-azure": [CLAIM]})
    assert "is no longer on" in problem


def test_a_page_that_does_not_open_is_reported_once(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(url: str) -> str:
        raise ConnectionResetError

    monkeypatch.setattr(check_sources, "fetch", fail)
    assert len(check_sources.outdated({"queue aws-azure": [CLAIM, CLAIM]})) == 1
