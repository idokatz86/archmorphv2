# Independent promises evaluation

The answer keys follow [The exam](../../docs/roadmap.md#the-exam),
[What a link means](../../docs/architecture.md#what-a-link-means), and
[Promises](../../docs/architecture.md#promises). The oracle uses no product code
or AI model. It checks the hand-worked verdicts and structured witnesses offline.

## Run from `server/`

```bash
uv run ruff check --config ruff.toml ../evals/promises
uv run ruff format --check --config ruff.toml ../evals/promises
uv run python ../evals/promises/solver.py
uv run python -m unittest discover -s ../evals/promises
uv run python ../evals/promises/run.py
```

The last command sends the 48 practice promises and three promises on each of
1,000 fixed-seed random systems to the local app via `POST /api/promises/check`.
It prints false `holds` first, separate from other disagreements. The default
run succeeds only when all practice answers and random verdicts agree. A missing
route, rejected request, or unrecognized response is an error, not `cannot_tell`.

The adapter sends `{graph, promises}` with one promise and reads the first
entry in `answers`. It reverses failure paths so they start at the promised
part and end at the loss. No expected answer is sent. Unit tests mock the
client; they exercise the runner and adapter, not the product checker.

## Rules the oracle uses

- `keeps_working` requires a part to run **and** remain reachable. First
  propagate stops: a required part, all receivers, or all placements of the
  same kind must stop to trigger the corresponding cause. Files, queues,
  topics and streams retain what they get and do not stop when receivers
  stop. Then find the running parts downstream of a stopped sender. They
  are cut off unless a still-running sender outside that area can reach them
  without passing through a stopped part. A closed loop cannot supply its
  own requests after losing its only ingress. Cut-off parts can still serve
  parts that need them. A weakened but reachable and running part still
  keeps working.
- An unknown link can be `needs`, `sends_to`, `placed_in` or absent, in its
  written direction. It can cause a failure or prevent one by adding a live
  receiver, another placement of the same kind, or a reachable sender.
  `broken` and `holds` require agreement across all interpretations and
  possible locations; mixed outcomes are `cannot_tell`. The oracle
  enumerates relevant link meanings. The fixed-seed random generator keeps at
  most four unknown links per system.
- Reach promises follow `needs` and `sends_to`, not `placed_in`. Unknown
  links can add possible routes, not remove certain routes. A load balancer,
  queue or topic with no recorded `sends_to` may send to parts that are
  recorded as needing it. Approval is tested by removing the approval part.
- Azure zone numbers are scoped by region. A bare Azure zone number assumes
  all recorded zoned parts share one known region. `any_zone` tests each
  `(region, zone)` separately for Azure; AWS and GCP zone names already
  identify the region. A missing zone might match the event, but the part
  might instead span zones or be a regional service that survives any single
  zone loss. An Azure zone number with no known region also leaves the loss
  uncertain. For `any_zone` the least damaging assessment loses only the
  definite parts of each event; the worst case can include parts with
  incomplete locations. Random explicit zone losses always name a recorded
  zone; a design without any named zones gets a node loss instead of a
  zone loss.

## What counts as evidence

- `broken`: use stable part IDs and a shortest certain path; any listed tie
  counts. Carry-out needs a shortest path to **each** of data and exit.
  If the promised part stops, trace satisfied stop causes to an initial
  loss, even if the part is also cut off. Otherwise follow senders backwards
  to a stopped part and then follow its stop causes. Minimize the whole
  trace, not just the sender portion. A certain `any_zone` witness identifies
  the failing zone, with a `region` for Azure when the bare number would
  not identify it. If a certain break has no trace shared by all
  interpretations (for example, different known zones fail under different
  link meanings), it has no single gradeable witness in this format. An
  unrecorded zone alone is not a proof of failure. Random comparisons grade
  verdicts only.
- `cannot_tell`: the key lists **all** missing facts that can change the
  verdict with other facts held fixed. For reach promises, a fact on any
  possible route without repeated parts counts, not just the shortest one.
  A response must name at least one fact and no facts outside the key.
  A fact is the endpoints of an unknown link in written order, the part and
  `"sends_to"` for unrecorded receivers, or the part and `"zone"` or
  `"region"` for a missing location.
- `holds`: the oracle checks the verdict. The hand-written sentence gives the
  reason; review the product's displayed proof separately, since this adapter
  does not grade proof prose, nor whether a broken part stops or is only cut off.

The fixtures use one default region per cloud (`us-east-1`, `westeurope`, and
`us-central1`); `region: null` means unknown. Omitted zones do not establish
either zone dependence or zone independence. Nodes are identified by their
keys, never by display name.

## Results

| Date | Product | Practice | Random | Exam | Wrong `holds` |
|---|---|---|---|---|---|
| 1 Jan 2027 | `ccac590` | 48 of 48 | 2,999 of 3,000 | **22 of 24, passed** | 0 |

The two exam mistakes:

- **System 6, promise 3: a real fault.** The product refused the loss of a region that no part is known to be in, although a needed part has no known region. It must say "cannot tell".
- **System 4, promise 1: right, but written differently.** The product also named the region of the lost Azure zone, and the key does not. It still counts as a mistake.

The random mistake says "cannot tell" where "broken" is certain.

**Read this with care.**

- The first sitting stopped at the refused question, after 17 of the 24 answers. The runner now counts a refusal as a mistake, and the second sitting asked the same product all questions.
- Before the exam, and without sending it to the product, an independent agent corrected rules of the solver that differed from `docs/architecture.md`: what an unknown link, an unknown zone and a closed loop can mean. Differences on random systems showed the need. The person who built the checker did not see the exam, and the agent reported only counts.
- After the exam, a review found that the solver ignored the region in a zone name such as `us-east-1a`. With that corrected, no answer in the key changes.
- The exam is now used. Later runs show that nothing broke, not how good the checker is. A new claim needs new questions.

## Held-out exam: owner only

**Checker builders must not look at `exam.json` or use the exam results to
improve the checker.** `solver.py` checks the key offline without sending the exam to the
product. Only the exam owner should run `uv run python ../evals/promises/run.py
--exam`, once after practice is finished and the checker is frozen. Treat an
incomplete run as no exam result; do not silently retry.

Per the [roadmap](../../docs/roadmap.md#the-exam), passing means **at least 22 of
24 exam answers correct and zero wrong `holds` across all 72 practice and exam
answers**. Publish the outcome and the mistakes. The random comparison is a
separate check; its disagreements also give the CLI a failing exit status.

A question that the product refuses (HTTP 422) counts as a mistake.

An opt-in flag prevents accidental execution, not disclosure: a file in a
public repository is visible to anyone. For a genuinely secret exam, the owner
must keep the final held-out set private until the sitting. These protected
evaluation files require owner review.
