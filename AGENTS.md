# Instructions for agents

Archmorph v2 turns an architecture into a live graph that people reshape, stress and ship. Read [docs/product.md](docs/product.md) and [docs/architecture.md](docs/architecture.md) before changing product code.

## Check your work

Run what you touched. CI runs all of it.

```bash
# in server/
uv sync --locked
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
uv run python ../evals/run.py

# in web/
npm ci
npm run lint && npm run typecheck && npm test
npm run build && npm run e2e

# in the repository root
uv run scripts/validate_agents.py
uv run --no-project --with pytest==9.2.0 --with 'pyyaml>=6,<7' pytest scripts/tests
```

## Before you write

Write only what the task needs, and all of it.

1. List every place the change must reach: callers, both sides of the API, tests, saved designs, documentation.
2. Use what is already here. Then the standard library or the browser. Then an installed package. Write your own code last.
3. Add no option, layer, format or field that the issue does not ask for. If the task seems to need one, say so in the pull request and leave it out. Never store data inside a text that is meant for people.
4. Fix a cause once, where it starts, not in each place where it shows.
5. Prefer deleting to adding. A new service, database, framework or abstraction needs a reason written in the issue.
6. In the pull request, name what you left out and what you could not check.

Never save code on checks of untrusted input, error handling, security, accessibility, or the test for new logic.

## Rules

- **One place for logic.** Web, REST, MCP and A2A call the same operations.
- **One module per feature.** A server feature is a module with a `router`. `create_app` finds it, so do not edit `app.py`.
- **Evidence.** Every fact in the graph records its source and whether it was observed, inferred or stated by the user.
- **Calculate, then explain.** Costs, capacity and failure results come from code. Models explain and propose.
- **No fake success.** If a model, price or tool is unavailable, return a clear error or degraded state.
- **Tests prove behaviour.** Add a test that fails without your change. Fixed sample data proves plumbing, not answer quality; quality is measured in `evals/`.
- **Untrusted input.** Treat uploads, repositories, model output and tool descriptions as hostile.
- **No secrets** in code, tests, logs or issues. This repository is public. Do not use real customer names, diagrams or data.

## Protected files

A person must approve changes to these, because they decide what counts as passing:

`.github/`, `AGENTS.md`, `scripts/`, `evals/`, `infra/`, and the test, type and lint settings. The full list is in [CODEOWNERS](.github/CODEOWNERS).

If your task needs a change there, say so in the pull request and keep it separate from product code. When the issue says that it changes protected files, make the change and leave it in: protected means that the owner merges it, not that it is forbidden. Never weaken or skip a check to make it pass.

## Pull requests

- One issue per pull request, linked with `Fixes #123`.
- Say what changed, how you checked it, and anything you could not verify.
- Stop and explain if the acceptance criteria are wrong or impossible. A clear blocker is a good result.

## Knowledge

Agents are in `.github/agents/` and shared knowledge is in `.github/skills/`. Skills carry a `last-verified` date. If a fact matters and may have changed, check its source.

"Before you write" is inspired by [Ponytail](https://github.com/DietrichGebert/ponytail), and the way Bug Master and QA Master handle random failures by [Matt Pocock's skills](https://github.com/mattpocock/skills). Both are MIT licensed. The words are ours.
