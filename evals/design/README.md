# Live evaluation of designs

Checks what the real model designs from a wish, and whether a change keeps the rest. It uses about 8,000 input and 2,600 output tokens for each design, so CI does not run it. Run it before changing the model, its settings, the instructions, the catalog names or the building blocks:

```bash
cd server
export ARCHMORPH_MODEL_ENDPOINT=https://NAME.openai.azure.com/openai/v1/
uv run python ../evals/design/run.py
```

`wishes.json` holds six wishes and three changes. A design passes when it has a part for each thing the wish asks for, every part is linked, it is not too large, it asks a question, and it answers in the language of the wish. A change passes when it adds what was asked, keeps every part with its ID and type, and loses or changes at most one link.

## Results

| Date | Rounds | Passed |
|---|---|---|
| 30 Dec 2026 | 3 | 26 of 27 |
| 30 Dec 2026, designs name the database engine, and a change keeps the kind of a link | 1 | 8 of 9 |

Both failures are the same change: "Send an email to the owner when an agent fails" did not get the alert or email product that the check expects. The last time it got a mail service outside the cloud; the first time was not recorded.

**Read this with care.** The AI lead wrote the wishes and the checks after the instructions, and did not change the instructions for them. Only `agents-azure` was used while writing the instructions. The first round also showed that the catalog had no product for alerts and email on Azure; they were added, and the check for changes became stricter, before these rounds. The checks find missing and lost parts. They do not say whether an architect would agree with the design.
