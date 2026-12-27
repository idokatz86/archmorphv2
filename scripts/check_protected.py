"""Fail when someone other than the owner changes a protected file in a pull request."""

import os
import sys

from merge_conductor import CODEOWNERS, gh, is_protected, protected_paths


def main() -> str | None:
    repo, author = os.environ["REPO"], os.environ["AUTHOR"]
    if author == repo.split("/")[0]:
        return None
    pages = gh(f"repos/{repo}/pulls/{os.environ['PR']}/files?per_page=100", "--paginate", "--slurp")
    files = {
        path
        for page in pages
        for file in page
        for path in (file["filename"], file.get("previous_filename"))
        if path
    }
    protected = protected_paths(CODEOWNERS.read_text())
    if touched := sorted(f for f in files if is_protected(f, protected)):
        return "The owner must merge this pull request. Protected files: " + ", ".join(touched)
    return None


if __name__ == "__main__":
    sys.exit(main())
