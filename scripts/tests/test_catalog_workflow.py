import os
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/ci.yml"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def history(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "remote", "add", "origin", str(tmp_path))
    catalog = tmp_path / "server/src/archmorph/catalog.json"
    catalog.parent.mkdir(parents=True)
    catalog.write_text("before")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    base = git(tmp_path, "rev-parse", "HEAD")
    (tmp_path / "other").write_text("unchanged catalog")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "unrelated")
    previous = git(tmp_path, "rev-parse", "HEAD")
    catalog.write_text("after")
    git(tmp_path, "commit", "-qam", "catalog")
    head = git(tmp_path, "rev-parse", "HEAD")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "check_catalog.py").write_text('print("catalog validated")\n')
    return tmp_path, {"base": base, "previous": previous, "head": head}


@pytest.mark.parametrize(
    ("reference", "validated"),
    [
        ("base", True),
        ("previous", True),
        ("head", False),
        ("missing", True),
        ("zero", True),
        ("empty", True),
    ],
)
def test_catalog_validation_compares_event_base(
    history: tuple[Path, dict[str, str]], reference: str, validated: bool
) -> None:
    repo, revisions = history
    revisions.update(missing="f" * 40, zero="0" * 40, empty="")
    workflow = WORKFLOW.read_text()
    step = workflow.split("      - name: Validate changed catalog types\n", 1)[1]
    assert "BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.before }}" in step
    script = textwrap.dedent(step.split("        run: |\n", 1)[1].split("\n      - run:", 1)[0])
    env = {**os.environ, "BASE_SHA": revisions[reference]}
    result = subprocess.run(
        ["bash", "-e", "-c", script], cwd=repo, env=env, capture_output=True, text=True, check=True
    )
    assert ("catalog validated" in result.stdout) is validated
