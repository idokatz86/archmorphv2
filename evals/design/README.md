# Live evaluation of designs

Checks what the real model designs from a wish, and whether a change keeps the rest. It uses about 8,000 input and 2,600 output tokens for each design, so CI does not run it. Run it before changing the model, its settings, the instructions, the catalog names or the building blocks:

```bash
cd server
export ARCHMORPH_MODEL_ENDPOINT=https://NAME.openai.azure.com/openai/v1/
uv run python ../evals/design/run.py
```

`wishes.json` holds six wishes and three changes. A design passes when it has a part for each thing the wish asks for, every part is linked, it is not too large, it asks a question, and it answers in the language of the wish. A change passes when it adds what was asked, keeps every part with its ID and type, and loses or changes at most one link.

## Held-out exam

`exam.json` starts with twelve independently written requests. The four AWS cases and four Google Cloud cases name their cloud; of the other four, three name Azure and one leaves the cloud unspecified. Run the exam separately from the wishes:

```bash
uv run python ../evals/design/run.py --exam
uv run python ../evals/design/run.py --exam hybrid-dns-aws
```

**Nobody may use the exam to improve the model instructions.** If a request fails, move the whole case (including its checks and any follow-up) to `wishes.json` and remove it from `exam.json` before anyone works on the failure. It is then a regression case, not held-out evidence.

The same runner checks both sets. The `why` field gives the vendor-backed reason for the rubric; it is for the reviewer, not sent to the model. When a request is too vague to justify a product, `needs` is empty: the reviewer should check that the questions clarify the workload rather than inventing it. Also review what type checks cannot prove, such as both directions of hybrid DNS, private access, actual data location, or approval before a refund. There are no live-model exam results yet.

## Results for wishes

| Date | Rounds | Passed |
|---|---|---|
| 30 Dec 2026 | 3 | 26 of 27 |
| 30 Dec 2026, designs name the database engine, and a change keeps the kind of a link | 2 | 16 of 18 |
| 30 Dec 2026, instructions say that a design has no other settings; a logic app counts too | 1 | 9 of 9 |

All failures are the same change: "Send an email to the owner when an agent fails" did not get the alert or email product that the check expects. Once it got a mail service outside the cloud, once a Standard logic app, and once it was not recorded. A logic app is a fair answer that the check had missed, so it counts from the last round on. One more round is left out, because the network failed halfway; in it, a changed design came back without questions once.

**Read this with care.** The AI lead wrote the wishes and the checks after the instructions, and did not change the instructions to pass them. Later rounds have small changes that a code review asked for. Only `agents-azure` was used while writing the instructions. The first round also showed that the catalog had no product for alerts and email on Azure; they were added, and the check for changes became stricter, before these rounds. The checks find missing and lost parts. They do not say whether an architect would agree with the design.
