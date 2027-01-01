# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6.0,<7"]
# ///
"""Check agent and skill files, or list skills whose facts are due for a check."""

import argparse
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

GITHUB = Path(__file__).resolve().parents[1] / ".github"
TOOLS = {"read", "search", "edit", "execute", "web", "agent"}
# Copilot replaces an unknown model without an error, so only names that were tested are allowed.
# The reasons for each choice are in the model-selection skill.
MODELS = {
    "claude-opus-5.5",
    "claude-sonnet-5.6",
    "gemini-4-carbon",
    "gpt-6.1-terra",
    "gpt-6.2-sol",
    "gpt-6.3-astra",
}


def load(path: Path) -> tuple[dict[str, Any], str]:
    match = re.match(r"---\n(.*?)\n---\n(.*)", path.read_text(), re.DOTALL)
    if not match:
        raise ValueError("missing frontmatter")
    return yaml.safe_load(match[1]), match[2]


def check_agent(path: Path, skills: set[str]) -> list[str]:
    meta, body = load(path)
    problems = []
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.agent\.md", path.name):
        problems.append(
            "GitHub allows only letters, digits, '.', '-' and '_' in the file name"
        )
    if not meta.get("name") or not meta.get("description"):
        problems.append("name and description are required")
    if not meta.get("tools") or set(meta["tools"]) - TOOLS:
        problems.append(f"tools must be a non-empty subset of {sorted(TOOLS)}")
    if meta.get("model") not in MODELS:
        problems.append(f"model must be one of {sorted(MODELS)}")
    if len(body) > 30_000:
        problems.append("the prompt is longer than GitHub's 30,000 character limit")
    if "## Boundaries" not in body:
        problems.append("missing a Boundaries section")
    for line in re.findall(r"^\*\*Skills:\*\*(.*)$", body, re.MULTILINE):
        if missing := set(re.findall(r"`([^`]+)`", line)) - skills:
            problems.append(f"unknown skills: {sorted(missing)}")
    return problems


def check_skill(path: Path) -> list[str]:
    meta, body = load(path)
    problems = []
    if meta.get("name") != path.parent.name:
        problems.append("name must match the folder")
    if not 1 <= len(meta.get("description", "")) <= 1024:
        problems.append("description must be 1 to 1024 characters")
    if verified(meta) > date.today():
        problems.append("last-verified is in the future")
    if "https://" not in body.partition("## Sources")[2]:
        problems.append("missing a Sources section with links")
    return problems


def verified(meta: dict[str, Any]) -> date:
    return date.fromisoformat(str(meta["metadata"]["last-verified"]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stale-after", type=int, metavar="DAYS")
    options = parser.parse_args()
    skill_files = sorted((GITHUB / "skills").glob("*/SKILL.md"))
    agent_files = sorted((GITHUB / "agents").glob("*.md"))

    if options.stale_after is not None:
        for path in skill_files:
            checked = verified(load(path)[0])
            if (date.today() - checked).days > options.stale_after:
                print(f"- [ ] `{path.parent.name}`, last checked {checked}")
        return 0

    names = {path.parent.name for path in skill_files}
    failed = not skill_files or not agent_files
    for path in [*agent_files, *skill_files]:
        try:
            problems = (
                check_agent(path, names) if path in agent_files else check_skill(path)
            )
        except (ValueError, KeyError, TypeError, yaml.YAMLError) as error:
            problems = [f"cannot be read: {error}"]
        for problem in problems:
            print(f"{path.relative_to(GITHUB)}: {problem}")
            failed = True
    print(f"checked {len(agent_files)} agents and {len(skill_files)} skills")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
