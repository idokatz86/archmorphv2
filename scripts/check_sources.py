#!/usr/bin/env python3
"""Check that every comparison in the catalog is backed by a sentence on a vendor page.

Without options it only compares the catalog with evals/catalog/evidence.json. With --online it
also opens each page and looks for the sentence, and prints what a person should look at again.
It ends with 3 when it found something, so that a crash is not taken for a finding.
"""

import argparse
import html
import http.client
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "server/src/archmorph/catalog.json"
PATTERNS = ROOT / "server/src/archmorph/patterns.json"
EVIDENCE = ROOT / "evals/catalog/evidence.json"
VENDORS = (
    "aws.amazon.com",
    "docs.aws.amazon.com",
    "learn.microsoft.com",
    "azure.microsoft.com",
    "cloud.google.com",
    "docs.cloud.google.com",
    "docs.github.com",
    "mariadb.com",
)


def blocks(patterns: list[dict]) -> dict[str, tuple[list[str], list[str]]]:
    """Return what the model reads and the sources of each building block for new designs."""
    return {
        f"block {block['id']}": (
            block["rules"]
            + [
                f"{part['name']} ({part['type']}): {part['why']}"
                for part in block["parts"]
            ]
            + [" ".join(link) for link in block["links"]]
            + [
                f"{q['question']} {' / '.join(q['options'])}"
                for q in block["questions"]
            ],
            block["sources"],
        )
        for block in patterns
    }


def comparisons(catalog: dict) -> dict[str, tuple[list[str], list[str]]]:
    """Return the text and the sources of each comparison and engine, under a readable name."""
    databases = catalog["databases"]
    items = [
        (c["name"], item) for c in catalog["capabilities"] for item in c["comparisons"]
    ]
    items += [("mysql", item) for item in databases["mysql"]["comparisons"]]
    found = {
        f"{name} {'-'.join(item['clouds'])}": (
            item["differences"],
            item.get("sources", []),
        )
        for name, item in items
    }
    for engine in databases["engines"]:
        if engine.get("difference"):
            source = engine.get("source")
            found[f"engine {engine['id']}"] = (
                [engine["difference"]],
                [source] if source else [],
            )
    return found


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))


def stated_numbers(text: str) -> set[str]:
    """Return the numbers that stand on their own, so not those in names such as S3 or IPv4."""
    return numbers(" ".join(re.findall(r"(?<![\w.])\d[\d.,]*(?!\w)", text)))


def mismatches(
    catalog: dict, evidence: dict, patterns: list[dict] | None = None
) -> list[str]:
    """List comparisons that do not belong together with their evidence.

    The evidence repeats the text it proves, so a fact cannot change without its proof.
    """
    found = comparisons(catalog) | blocks(patterns or [])
    problems = [
        f"{name}: evidence for something that is not in the catalog"
        for name in evidence.keys() - found.keys()
    ]
    for name, (text, urls) in found.items():
        proof = evidence.get(name, {"text": [], "claims": []})
        claims = proof["claims"]
        if not claims:
            problems.append(f"{name}: no evidence")
        if proof["text"] != text:
            problems.append(
                f"{name}: the text changed; check it again and update its evidence"
            )
        if set(urls) != {claim["source"] for claim in claims}:
            problems.append(
                f"{name}: the sources in the catalog and in the evidence differ"
            )
        quoted = numbers(" ".join(claim["quote"] for claim in claims))
        for number in sorted(stated_numbers(" ".join(text)) - quoted):
            problems.append(f"{name}: no quote has the number {number}")
        for claim in claims:
            address = urlsplit(claim["source"])
            if address.scheme != "https" or address.hostname not in VENDORS:
                problems.append(f"{name}: {claim['source']} is not a vendor page")
            if len(claim["quote"].split()) < 5:
                problems.append(f"{name}: the quote is too short: {claim['quote']}")
    return sorted(problems)


def plain(text: str) -> str:
    """Keep the words and numbers, so that layout and punctuation do not matter."""
    text = re.sub(r"[`*_\\]", "", html.unescape(text))
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"[^a-z0-9%$.]+", " ", text.lower()).strip()


def page_text(page: str) -> str:
    page = re.sub(r"<(script|style|svg)\b.*?</\1>", " ", page, flags=re.S)
    # These tags do not separate words.
    page = re.sub(r"</?(a|b|i|em|strong|code|span|sup|var)\b[^>]*>", "", page)
    return plain(re.sub(r"<[^>]+>", " ", page))


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=40) as response:
        return response.read().decode(errors="replace")


def read(url: str) -> str | None:
    """Return the text of a page, or None when it does not open on the second try either."""
    for _ in range(2):
        try:
            return page_text(fetch(url))
        except (OSError, http.client.HTTPException):
            continue
    return None


def outdated(evidence: dict) -> list[str]:
    """List claims whose sentence is no longer on the page."""
    urls = sorted(
        {claim["source"] for proof in evidence.values() for claim in proof["claims"]}
    )
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = dict(zip(urls, pool.map(read, urls), strict=True))
    problems = []
    for name, proof in evidence.items():
        for claim in proof["claims"]:
            text = pages[claim["source"]]
            if text is None:
                problems.append(f"- {name}: this page did not open: {claim['source']}")
            elif plain(claim["quote"]) not in text:
                problems.append(
                    f'- {name}: "{claim["quote"]}" is no longer on {claim["source"]}'
                )
    return list(dict.fromkeys(problems))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--online", action="store_true", help="also look for each sentence"
    )
    online = parser.parse_args().online
    evidence = json.loads(EVIDENCE.read_text())
    problems = mismatches(
        json.loads(CATALOG.read_text()), evidence, json.loads(PATTERNS.read_text())
    )
    if online:
        problems += outdated(evidence)
    print("\n".join(problems), end="\n" if problems else "")
    print(f"{len(evidence)} comparisons, {len(problems)} problems", file=sys.stderr)
    return 3 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
