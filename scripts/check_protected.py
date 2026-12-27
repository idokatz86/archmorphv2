"""Fail when a pull request changes a protected file, so that only the owner can merge it."""

import os
import sys

from merge_conductor import CODEOWNERS, changed_files, gh, is_protected, protected_paths


def main() -> str | None:
    protected = protected_paths(CODEOWNERS.read_text())
    files = changed_files(gh, os.environ["REPO"], int(os.environ["PR"]))
    if touched := [f for f in files if is_protected(f, protected)]:
        return "The owner must merge this pull request. Protected files: " + ", ".join(touched)
    return None


if __name__ == "__main__":
    sys.exit(main())
