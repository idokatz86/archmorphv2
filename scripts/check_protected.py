"""Report whether a pull request changes protected files, which only the owner may merge.

When anything is unclear it reports nothing. The missing check then blocks the merge.
"""

import os

from merge_conductor import (
    CODEOWNERS,
    Gh,
    changed_files,
    gh,
    is_protected,
    protected_paths,
)


def check(
    call: Gh, repo: str, sha: str, protected: list[str]
) -> tuple[str, str] | None:
    """Return the status for this commit, or None when it is not safe to report one."""
    pages = call(
        f"repos/{repo}/commits/{sha}/pulls?per_page=100", "--paginate", "--slurp"
    )
    pulls = [
        pull["number"]
        for page in pages
        for pull in page
        if pull["state"] == "open"
        and pull["head"]["sha"] == sha
        and pull["base"]["ref"] == "main"
    ]
    files = [file for number in pulls for file in changed_files(call, repo, number)]
    # A push or retarget during the check would make the list describe something else.
    for number in pulls:
        pull = call(f"repos/{repo}/pulls/{number}")
        if pull["head"]["sha"] != sha or pull["base"]["ref"] != "main":
            return None
    if not files:
        return None
    if touched := [f for f in files if is_protected(f, protected)]:
        return "failure", f"Owner must merge: {', '.join(touched)}"[:140]
    return "success", "No protected files changed"


def main() -> None:
    repo, sha = os.environ["REPO"], os.environ["SHA"]
    result = check(gh, repo, sha, protected_paths(CODEOWNERS.read_text()))
    if not result:
        print(
            "not reporting: no stable open pull request to main has this commit as its head"
        )
        return
    state, text = result
    print(state, text)
    gh(
        f"repos/{repo}/statuses/{sha}",
        "-f",
        "context=protected-files",
        "-f",
        f"state={state}",
        "-f",
        f"description={text}",
    )


if __name__ == "__main__":
    main()
