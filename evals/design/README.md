# Design evaluation

The live evaluation checks what the real model designs from a wish and whether a follow-up keeps the rest. It costs money and does not run in CI. From `server/`, with Azure credentials and `ARCHMORPH_MODEL_ENDPOINT` configured:

```bash
uv run python ../evals/design/run.py                  # open practice
uv run python ../evals/design/run.py --exam           # independent examiner only
uv run python ../evals/design/run.py --exam --aggregate
```

`wishes.json` is open practice: 20 requests and six follow-up changes. Historical results used older checks and are not directly comparable under this rubric.

## Held-out exam

The current exam was written independently on 1 January 2027, after nine old exam requests had become practice. The three remaining old requests had also been used twice and are now practice. The replacement started with 12 requests and two follow-up changes, drawn from multiple clouds, with neutral case IDs. After two requests were disclosed and moved to practice, 10 requests and one follow-up remain.

**Keep the new exam, rubrics, saved designs and detailed runner output away from model and prompt builders.** The examiner should report aggregate measurements and variation over multiple runs, not a single run. If a case is needed for diagnosis or prompt improvement, retire it from the exam and move the entire case and its follow-ups to `wishes.json` first. It no longer counts as unseen evidence. Treat production misses as regression cases, not as fresh held-out evidence once builders have seen them.

`--exam --aggregate` runs the full exam and prints only passed, failed, not measured, and counts of problem flags by category for each score. One step can have multiple flags. It also works with `--save FILE`, but **the saved file is detailed and private**, not an aggregate report.

## What is checked

- `needs` lists required roles with acceptable catalog types for each; `avoid` lists incompatible types. A `direct` alternative names allowed source and destination types for a `sends_to` link. An `embedded` alternative checks for explicit configuration in the reason of an eligible node, not elsewhere in the answer. These checks do not prove deployment or correctness.
- Parts must be linked in a multi-part design. A legitimate one-part design does not need a self-link. Where specified, the runner checks region, engine and answer script. Questions are expected unless a step explicitly marks them optional. For vague requests judge whether the questions clarify the workload before choosing products.
- `smallest` lists the parts of a minimal credible design, not a mandatory bill of materials. An empty list means questions first. `most` is that count plus 30% rounded up, with at least two extra parts. A follow-up's list is for the whole changed design.
- A follow-up checks new requested parts, preserves all previous IDs and types, and tolerates at most one removed or changed link. Each follow-up can add its own exclusions and size limit.
- `why` explains the rubric and cites vendor guidance; it is never sent to the model. Type checks do not prove configuration, permission scope, or whether the requested behavior works. Review the `check_by_hand` items and saved designs before drawing quality conclusions. The printed score counts only automatic checks. Repeat real runs and inspect the spread; offline checks and fixed responses test the runner, not the model.

Before scoring the revised rubric, the owner made two size decisions for both sets: only built parts count (exclude `archmorph_external` and `archmorph_on_premises`); a shared multi-team platform (`platform: true`) gets 20 built parts at first and 22 after any change, regardless of `most`. The runner also reports the examiner's stricter size score using `most` and all visible parts. Exit status uses the owner's score; `--save` records `problems` and `strict_problems`.

A busy model (HTTP 429, or 503 with `Retry-After`) gets up to three additional attempts, with a 20-second pause before each. If still busy, the step and any dependent steps are **not measured**, excluded from the score, and the run exits 1. Other HTTP errors are not retried and count as failures; dependent steps for which no design was returned are not measured. `--save FILE` records designs and missing measurements for the examiner.

## Results, 1 January 2027

Model: `gpt-6.2-sol`, version 2026-11-17, medium reasoning. "Before" is commit `61dbaa7`; "after" is the change that decides the size first, prefers services over own code and shows one network part.

| Held-out exam, 14 steps | Round 1 | Round 2 | Together | Together, examiner's stricter sizes |
|---|---|---|---|---|
| Before | 7 | 8 | 15 of 28 | 10 of 28 |
| **After** | 11 | 13 | **24 of 28** | 16 of 28 |

The builder saw only these totals until the exam was over, and did not change the instructions afterwards. All four misses after the change were an AWS key or deployment role that the design wrote in the reason of another part. The examiner now accepts that, but the score stays as it was. Those two requests moved to practice, so the exam now has 11 steps and has been used once.

| Practice, after the change | Steps | Passed |
|---|---|---|
| Round 1 | 23 | 23 |
| Round 2 | 23 | 22: `files-gcp` had one part too many |
| Round 3, with the two requests from the exam | 26 | 24: the cross-account role of `release-platform-aws` stood on a part that the check did not look at. The examiner corrected the check, and the same designs then pass |

**Read this with care.** In these runs the runner repeated every 503, so an unusable answer of the model may have got a second chance, before and after the change alike; since then it only repeats when the model is busy. The instructions were written with the practice requests in view, so only the exam says something about new requests, and 28 steps are few. The automatic checks do not replace an architect: nobody has done the checks by hand yet. Under the examiner's stricter sizes many designs are still one to three parts larger than the smallest credible one.

## Offline checks

From `server/`, these validate the JSON, catalog types and size budgets or exercise the runner with local doubles. They do not start the app or call a model:

```bash
PYTHONPATH=src uv run python ../evals/design/run.py --validate
PYTHONPATH=src uv run python ../evals/design/run.py --exam --validate
PYTHONPATH=src uv run python -m unittest discover -s ../evals/design
```

## Historical results — older checks, not comparable to the current scores

### Exam result

| Date | Rounds | Passed |
|---|---|---|
| 1 Jan 2027 | 1 | 4 of 14 |

Model: `gpt-6.2-sol`, version 2026-11-17, medium reasoning, with the code of commit `6a31eb0` and the checks as they were written in #146. Passed: `hybrid-dns-aws`, `nightly-csv-aws` and its change, `sensor-replay-aws`. After the run a code review asked for fairer checks: some more products count, and hybrid DNS also needs a forwarding rule. The result above was not calculated again. The designs were not saved, so nobody has checked the four passes by hand.

- **Too large: 9 of the 10 failures.** A design had 11 to 14 parts where the exam allows 7 to 13. In all of these every needed part was there. One also had a part outside the cloud that the request ruled out.
- **Too vague to design: 2 of those 9.** "Boss says we need something in the cloud" got 11 parts, and "need gcp for the team by friday" got 7. The exam expects questions and at most 3 parts.
- **Missing: 1.** A nightly export from a SQL Server in the company's own data centre had no product that the check accepted for the scheduled pull. The check then missed two kinds of function app, so this one may be the fault of the check.

The wishes did not show this, because they allow 28 parts. The exam is right to be stricter: a design that is larger than needed costs money and hides what matters.

### Results for wishes

| Date | Rounds | Passed |
|---|---|---|
| 30 Dec 2026 | 3 | 26 of 27 |
| 30 Dec 2026, designs name the database engine, and a change keeps the kind of a link | 2 | 16 of 18 |
| 30 Dec 2026, instructions say that a design has no other settings; a logic app counts too | 1 | 9 of 9 |
| 1 Jan 2027, smaller designs, and questions first for a vague request | 1 | 14 of 19 |
| 1 Jan 2027, requests go the whole way to a data centre, and what the person asks for wins | 1 | 13 of 19 |

The last two rows include the nine requests, and one change, that had failed the exam: in both rounds 5 of those 10 pass. All nine older steps passed in the first round and eight in the second, in which `mysql-shop` once had no entry for the customers. Four extra rounds of `agents-azure` all added the email. Three rounds while the instructions were written passed 14, 13 and 15 of 19, so one round is not exact. Both vague requests now get 2 or 3 parts and questions. What fails in both rounds:

- `donation-webhooks-azure` has 10 parts, and 8 are allowed.
- `regional-meter-sql-gcp` shows the sender and the analysts as parts outside the cloud, and has 8 parts of 7.
- `handbook-agent-aws` shows the identity of the agent, but not with one of the types that the check accepts.
- `warehouse-export-azure` keeps the files in a storage account and runs the export in the data centre. The check wants a container or a file share, and a scheduled pull from Azure.
- The change of `thumbnails-gcp` has no questions.

The instructions now know these requests, so this is no proof for new ones. That needs a new exam.

All failures in December are the same change: "Send an email to the owner when an agent fails" did not get the alert or email product that the check expects. Once it got a mail service outside the cloud, once a Standard logic app, and once it was not recorded. A logic app is a fair answer that the check had missed, so it counts from the last round on. One more round is left out, because the network failed halfway; in it, a changed design came back without questions once.

**Read this with care.** The AI lead wrote the wishes and the checks after the instructions, and did not change the instructions to pass them. Later rounds have small changes that a code review asked for. Only `agents-azure` was used while writing the instructions. The first round also showed that the catalog had no product for alerts and email on Azure; they were added, and the check for changes became stricter, before these rounds. The checks find missing and lost parts. They do not say whether an architect would agree with the design.
