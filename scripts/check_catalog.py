#!/usr/bin/env python3
"""Check that every Terraform type in the catalog exists in the provider's documentation."""

import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "server/src/archmorph/catalog.json"
DOCS = "https://raw.githubusercontent.com/hashicorp/terraform-provider-{}/main/website/docs/r/{}.html.markdown"
# Real aliases that have no page of their own.
ALIASES = {"aws_alb": "aws_lb"}


def catalog_types(catalog: dict) -> set[str]:
    services = [s for c in catalog["capabilities"] for s in c["services"].values()]
    types = {
        t
        for s in services
        for t in (s["terraform_type"], *(s.get("other_types") or []))
    }
    # Helpers can also belong to Terraform itself, which these providers do not document.
    helpers = {t for h in catalog.get("helpers", []) for t in h["terraform_types"]}
    types |= {t for t in helpers if t.startswith(("aws_", "azurerm_", "google_"))}
    return types | {
        t for p in catalog.get("products", []) for t in p["terraform_types"]
    }


def is_documented(terraform_type: str) -> bool:
    terraform_type = ALIASES.get(terraform_type, terraform_type)
    provider, name = terraform_type.split("_", 1)
    # A few pages keep the provider prefix in the file name.
    pages = [name, terraform_type]
    if provider == "google" and name.endswith(
        ("_iam_policy", "_iam_binding", "_iam_member")
    ):
        pages.append(name.rsplit("_", 1)[0])
    for page in pages:
        try:
            with urllib.request.urlopen(
                DOCS.format(provider, page), timeout=20
            ) as response:
                # A shared page, such as compute_instance_iam, does not name its own file as a type.
                if re.search(
                    rf"\b{re.escape(terraform_type)}\b", response.read().decode()
                ):
                    return True
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
    return False


def main() -> int:
    types = sorted(catalog_types(json.loads(CATALOG.read_text())))
    unknown = [t for t in types if not is_documented(t)]
    for terraform_type in unknown:
        print(f"::error::{terraform_type} is not in the provider's documentation")
    print(f"{len(types)} types checked, {len(unknown)} unknown")
    return int(not types or bool(unknown))


if __name__ == "__main__":
    sys.exit(main())
