"""Report whether a pull request changes protected files, which only the owner may merge."""

import os

from merge_conductor import CODEOWNERS, changed_files, gh, is_protected, protected_paths


def main() -> None:
    repo, sha = os.environ["REPO"], os.environ["SHA"]
    protected = protected_paths(CODEOWNERS.read_text())
    pulls = [
        pull["number"]
        for pull in gh(f"repos/{repo}/commits/{sha}/pulls")
        if pull["state"] == "open" and pull["head"]["sha"] == sha
    ]
    if not pulls:
        print("no open pull request has this commit as its head")
        return
    touched = [f for n in pulls for f in changed_files(gh, repo, n) if is_protected(f, protected)]
    state = "failure" if touched else "success"
    text = f"Owner must merge: {', '.join(touched)}" if touched else "No protected files changed"
    print(state, text)
    gh(
        f"repos/{repo}/statuses/{sha}",
        "-f",
        "context=protected-files",
        "-f",
        f"state={state}",
        "-f",
        f"description={text[:140]}",
    )


if __name__ == "__main__":
    main()
