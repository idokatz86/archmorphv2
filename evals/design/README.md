# Live evaluation of designs

Checks what the real model designs from a wish, and whether a change keeps the rest. It uses about 8,000 input and 2,600 output tokens for each design, so CI does not run it. Run it before changing the model, its settings, the instructions, the catalog names or the building blocks:

```bash
cd server
export ARCHMORPH_MODEL_ENDPOINT=https://NAME.openai.azure.com/openai/v1/
uv run python ../evals/design/run.py
```

`wishes.json` holds six wishes with three changes, and the nine requests that failed the held-out exam. A design passes when it has a part for each thing the wish asks for, every part is linked, it is not too large, it asks a question, and it answers in the language of the wish. A change passes when it adds what was asked, keeps every part with its ID and type, and loses or changes at most one link.

## Held-out exam

Twelve requests and two changes were written by someone who did not write the instructions. Nine requests failed and moved to `wishes.json`, so `exam.json` holds three. **That is too few for another exam: add new independent requests first,** and report the result of the new requests apart from these three, which are known to have passed once. Run the exam separately from the wishes:

```bash
uv run python ../evals/design/run.py --exam
uv run python ../evals/design/run.py --exam hybrid-dns-aws
```

The score counts only what the program can check. Add `--save FILE` to keep each design with its questions, and read it before you publish a result; the run also prints what to check by hand.

**Nobody may use the exam to improve the model instructions.** If a request fails, move the whole case (including its checks and any follow-up) to `wishes.json` and remove it from `exam.json` before anyone works on the failure. It is then a regression case, not held-out evidence.

The same runner checks both sets. The `why` field gives the vendor-backed reason for the rubric; it is for the reviewer, not sent to the model. When a request is too vague to justify a product, `needs` is empty: the reviewer should check that the questions clarify the workload rather than inventing it. Also review what type checks cannot prove, such as both directions of hybrid DNS, private access, actual data location, or approval before a refund.

### Exam result

| Date | Rounds | Passed |
|---|---|---|
| 1 Jan 2027 | 1 | 4 of 14 |

Model: `gpt-6.2-sol`, version 2026-11-17, medium reasoning, with the code of commit `6a31eb0` and the checks as they were written in #146. Passed: `hybrid-dns-aws`, `nightly-csv-aws` and its change, `sensor-replay-aws`. After the run a code review asked for fairer checks: some more products count, and hybrid DNS also needs a forwarding rule. The result above was not calculated again. The designs were not saved, so nobody has checked the four passes by hand.

- **Too large: 9 of the 10 failures.** A design had 11 to 14 parts where the exam allows 7 to 13. In all of these every needed part was there. One also had a part outside the cloud that the request ruled out.
- **Too vague to design: 2 of those 9.** "Boss says we need something in the cloud" got 11 parts, and "need gcp for the team by friday" got 7. The exam expects questions and at most 3 parts.
- **Missing: 1.** A nightly export from a SQL Server in the company's own data centre had no product that the check accepted for the scheduled pull. The check then missed two kinds of function app, so this one may be the fault of the check.

The wishes did not show this, because they allow 28 parts. The exam is right to be stricter: a design that is larger than needed costs money and hides what matters.

## Results for wishes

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
