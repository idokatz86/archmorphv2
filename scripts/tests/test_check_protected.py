import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_protected import check


def pull(number: int, base: str = "main", sha: str = "abc") -> dict[str, Any]:
    head = {"sha": sha}
    return {"number": number, "state": "open", "head": head, "base": {"ref": base}}


def run(
    pages: list[Any], files: dict[int, str], later: dict[str, Any] | None = None
) -> Any:
    def call(path: str, *_: str) -> Any:
        if "/commits/" in path:
            return pages
        number = int(path.split("/pulls/")[1].split("/")[0])
        if "/files" in path:
            return [[{"filename": files[number]}]]
        return {"changed_files": 1, **(later or pull(number))}

    result = check(call, "o/r", "abc", [".github/"])
    return result and result[0]


@pytest.mark.parametrize(
    ("pages", "files", "expected"),
    [
        ([[pull(1)]], {1: "server/a.py"}, "success"),
        ([[pull(1)]], {1: ".github/x.yml"}, "failure"),
        ([[pull(1)], [pull(2)]], {1: "server/a.py", 2: ".github/x.yml"}, "failure"),
        ([[pull(1, base="other")]], {1: "server/a.py"}, None),
        ([[]], {}, None),
    ],
)
def test_status_for_a_commit(
    pages: list[Any], files: dict[int, str], expected: str | None
) -> None:
    assert run(pages, files) == expected


@pytest.mark.parametrize("later", [pull(1, sha="new"), pull(1, base="other")])
def test_no_status_when_the_pull_request_changes_during_the_check(
    later: dict[str, Any],
) -> None:
    assert run([[pull(1)]], {1: "server/a.py"}, later) is None
