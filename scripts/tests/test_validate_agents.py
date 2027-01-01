import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from validate_agents import check_agent

AGENT = """---
name: Test
description: "Does a test."
model: {model}
tools: [read]
---

## Boundaries

None.
"""


@pytest.mark.parametrize(
    ("model", "accepted"),
    [
        ("gpt-6.2-sol", True),
        ("GPT-6.2 Sol", False),
        ("gpt-6.2-soll", False),
        ("", False),
    ],
)
def test_only_tested_model_names_are_accepted(
    tmp_path: Path, model: str, accepted: bool
) -> None:
    path = tmp_path / "test.agent.md"
    path.write_text(AGENT.format(model=model))
    assert (not check_agent(path, set())) is accepted
