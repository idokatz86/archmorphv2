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
EVIDENCE = ROOT / "evals/catalog/evidence.json"
VENDORS = (
    "aws.amazon.com",
    "docs.aws.amazon.com",
    "learn.microsoft.com",
    "azure.microsoft.com",
    "cloud.google.com",
    "docs.cloud.google.com",
    "mariadb.com",
)


def comparisons(catalog: dict) -> dict[str, list[str]]:
    """Return the sources of each comparison and engine, under a readable name."""
    found = {
        f"{capability['name']} {'-'.join(item['clouds'])}": item.get("sources", [])
        for capability in catalog["capabilities"]
        for item in capability["comparisons"]
    }
    databases = catalog["databases"]
    for item in databases["mysql"]["comparisons"]:
        found[f"mysql {'-'.join(item['clouds'])}"] = item.get("sources", [])
    for engine in databases["engines"]:
        if engine.get("source"):
            found[f"engine {engine['id']}"] = [engine["source"]]
    return found


def mismatches(catalog: dict, evidence: dict) -> list[str]:
    """List comparisons whose sources and evidence do not belong together."""
    sources = comparisons(catalog)
    problems = [
        f"{name}: evidence for something that is not in the catalog"
        for name in evidence.keys() - sources.keys()
    ]
    for name, urls in sources.items():
        claims = evidence.get(name, [])
        if not claims:
            problems.append(f"{name}: no evidence")
        if set(urls) != {claim["source"] for claim in claims}:
            problems.append(f"{name}: the sources in the catalog and in the evidence differ")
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
    urls = sorted({claim["source"] for claims in evidence.values() for claim in claims})
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = dict(zip(urls, pool.map(read, urls), strict=True))
    problems = []
    for name, claims in evidence.items():
        for claim in claims:
            text = pages[claim["source"]]
            if text is None:
                problems.append(f"- {name}: this page did not open: {claim['source']}")
            elif plain(claim["quote"]) not in text:
                problems.append(f'- {name}: "{claim["quote"]}" is no longer on {claim["source"]}')
    return list(dict.fromkeys(problems))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", help="also look for each sentence")
    online = parser.parse_args().online
    evidence = json.loads(EVIDENCE.read_text())
    problems = mismatches(json.loads(CATALOG.read_text()), evidence)
    if online:
        problems += outdated(evidence)
    print("\n".join(problems), end="\n" if problems else "")
    print(f"{len(evidence)} comparisons, {len(problems)} problems", file=sys.stderr)
    return 3 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
