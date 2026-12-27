---
name: model-selection
description: "Choose, evaluate, upgrade or replace AI models, and build evaluation sets. Use when picking a model for a task, comparing cost and quality, reviewing a new release, or judging whether AI output is good enough."
metadata:
  last-verified: "2026-12-27"
---

# Model selection and evaluation

## Rules

1. Code asks for a **role**. One configuration file maps the role to a model.
2. Pin the version. An alias that changes silently makes results impossible to compare.
3. Switch on evaluation results, not on release notes or public leaderboards.
4. Use the cheapest model that passes. Raise reasoning effort before moving to a larger model.
5. Keep one tested fallback, ideally from a different vendor.

## Starting point

| Role | Model | USD per 1M tokens, input / output |
|---|---|---|
| Fast classification | GPT-6 Luna | 0.10 / 0.50 |
| Main reasoning and vision | GPT-6.2 Sol | 2 / 10 |
| Independent critic | Claude Opus 5.6 | 4 / 20 |
| Deep analysis on request | GPT-6.3 Astra | 8 / 40 |

These are starting points, not measured winners. OpenAI prices are GitHub Copilot's published rates; the Claude price is a third-party listing for Microsoft Foundry. Confirm price, region, quota and data terms where you will deploy. Larger inputs can cost more: Copilot lists double the input rate above 272,000 tokens for these OpenAI models.

## Building an evaluation set

- Begin with 20 to 50 real tasks that cover common, difficult, unclear, hostile and unsupported cases.
- Write the expected result, or a checkable rule, before running any model.
- Keep a held-out part that is never used for prompt tuning.
- Add every production failure.

## Scoring

1. **Code** for anything exact: schema, nodes found, arithmetic, tool validation.
2. **People** for a sample, to define what good means.
3. **A model as judge** only after it agrees with people. Use a clear rubric and a judge from another vendor.

Run each case several times. Report pass rate, spread, cost per successful task and p95 time.

## Changing a model

1. Run the full set on the current and new model with the same prompts.
2. Look at the cases that got worse, not only the average.
3. Check cost, speed, refusals, output format and safety.
4. Release to a small share, watch, then expand. Keep the old one ready.

## Sources

- [Foundry models sold by Azure](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure)
- [GitHub Copilot models and pricing](https://docs.github.com/en/copilot/reference/copilot-billing/models-and-pricing)
- [Azure AI Foundry prices (third party)](https://models.litellm.ai/providers/azure_ai)
