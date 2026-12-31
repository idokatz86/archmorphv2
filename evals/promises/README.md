# Independent promises evaluation

The answer keys were written from [The exam](../../docs/roadmap.md#the-exam) and
[What a link means](../../docs/architecture.md#what-a-link-means), without reading
the product's promise checker or its tests. The oracle uses no product code or AI
model. It checks the hand-worked verdicts and structured witnesses offline.

## Run from `server/`

```bash
uv run ruff check --config ruff.toml ../evals/promises
uv run python ../evals/promises/solver.py
uv run python -m unittest discover -s ../evals/promises
uv run python ../evals/promises/run.py
```

The last command sends the 48 practice promises and three promises on each of
1,000 fixed-seed random systems to the local app via `POST /api/promises/check`.
It prints false `holds` first, separate from other disagreements. The default
run succeeds only when all practice answers and random verdicts agree. A missing
route, rejected request, or unrecognized response is an error, not `cannot_tell`.

The route did not exist on `main` when this evaluation was written. `post_check`
is the provisional adapter: it sends one `{graph, promise}` at a time and
expects a result object with `status`, `paths` for `broken`, `missing` for
`cannot_tell`, and the failing `failure` event for a broken `any_zone` promise.
When the API contract lands, adapt the transport here without changing the
rules, cases, or expected answers to fit the server. No expected answer is sent.

## What counts as evidence

- `broken`: use stable part IDs and a shortest certain path; any listed tie
  counts. Carry-out needs a shortest path to **each** of data and exit.
  For a failure, the path traces a stopped part to an initial loss through
  rules whose full failure conditions were met (e.g. all targets stopped).
- `cannot_tell`: name a recorded missing fact. The two entries in a fact name
  the endpoints of an unknown link, the part and its missing `sends_to`
  targets, or the part and its missing `zone` or `region`.
- `holds`: the oracle checks the verdict. The hand-written sentence gives the
  reason; review the product's displayed proof separately, since this adapter
  does not grade proof prose.

The fixtures use one default region per cloud (`us-east-1`, `westeurope`, and
`us-central1`); `region: null` means unknown. Omitted zones mean unknown, not
zone-independent. Nodes are identified by their keys, never by display name.

## Held-out exam: owner only

**Nobody may look at `exam.json` or use the exam results to improve the
checker.** `solver.py` checks the key offline without sending the exam to the
product. Only the exam owner should run `uv run python ../evals/promises/run.py
--exam`, once after practice is finished and the checker is frozen. Treat an
incomplete run as no exam result; do not silently retry.

Per the [roadmap](../../docs/roadmap.md#the-exam), passing means **at least 22 of
24 exam answers correct and zero wrong `holds` across all 72 practice and exam
answers**. Publish the outcome and the mistakes. The random comparison is a
separate check; its disagreements also give the CLI a failing exit status.

An opt-in flag prevents accidental execution, not disclosure: a file in a
public repository is visible to anyone. For a genuinely secret exam, the owner
must keep the final held-out set private until the sitting. These protected
evaluation files require owner review.
