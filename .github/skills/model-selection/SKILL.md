---
name: model-selection
description: "Choose, evaluate, upgrade or replace AI models, and build evaluation sets. Use when picking a model for a task, comparing cost and quality, reviewing a new release, or judging whether AI output is good enough."
metadata:
  last-verified: "2026-12-28"
---

# Model selection and evaluation

## Rules

1. Code asks for a **role**. One configuration file maps the role to a model.
2. Pin the version. An alias that changes silently makes results impossible to compare.
3. Switch on evaluation results, not on release notes or public leaderboards.
4. Use the cheapest model that passes. Test more reasoning effort against a larger model: neither is always cheaper for each success.
5. Keep one tested fallback, ideally from a different vendor.
6. Let a model from another vendor review what the first one wrote. Models share blind spots with themselves.
7. Check what the provider keeps. It can differ between two models of the same family.

## Models in GitHub Copilot, 28 December 2026

USD for a million tokens, input / output, at Copilot's standard rate. Prices in Azure differ.

| Model | Price | GitHub suggests it for |
|---|---|---|
| GPT-6 Luna, Claude Haiku 5.5 | 0.10 / 0.50 | Small and routine work |
| MAI Code 2 | 0.50 / 2.50, doubles on 17 May 2027 | Complex coding |
| GPT-6.1 Terra | 1 / 5 | Everyday agent work |
| GPT-6.2 Sol | 2 / 10 | Complex coding, efficient reasoning |
| Claude Sonnet 5.6 | 2 / 10 | Everyday coding and knowledge work |
| Claude Opus 5.5 | 4 / 20 | Long coding and knowledge work |
| Claude Opus 5.6 | 4 / 20 | Same, in fewer steps. **Keeps prompts and answers by default** |
| Gemini 4 Carbon | 4 / 20 | Security-focused work |
| GPT-6.3 Astra | 8 / 40 | Long autonomous work |

Above 272,000 input tokens, GPT models cost twice as much for input and 1.5 times for output. Copilot Fusion is a router with a changing set of models: good for coding, unsuitable where results must be comparable.

**Data:** GitHub has zero-retention agreements for these models except Claude Opus 5.6 and Claude Fable, unless your enterprise has special approval. Do not use those two for customer or confidential material.

**Evidence is thin.** Most claims come from the vendors. Treat every choice as a starting point and measure it on your own tasks.

## Which model for which agent

| Work | Agents | Model | Why |
|---|---|---|---|
| Building | Backend, Bug, FE, UX | `claude-opus-5.5` | Long tasks with many steps, under zero retention |
| Checking and precise technical work | QA, CISO, API, Cloud, DevOps, GitHub, Performance | `gpt-6.2-sol` | Strong reasoning at half the price, and a different vendor from the builders |
| Hands-on security | CISO Security Agent | `gemini-4-carbon` | GitHub suggests it for security. A third vendor's view |
| Rare decisions with large consequences | CEO, CTO, CLO | `gpt-6.3-astra` | Used seldom, so the price matters little |
| Research, planning and writing | PM, CCO, CRO, Venture Advisory, VP R&D | `claude-sonnet-5.6` | Good writing at a low price |
| Coordination | Scrum | `gpt-6.1-terra` | Simple, frequent work |

The names are set in each agent file. `scripts/validate_agents.py` refuses unknown ones, because Copilot replaces them silently.

## Building an evaluation set

- Begin with 20 to 50 real tasks that cover common, difficult, unclear, hostile and unsupported cases.
- Write the expected result, or a checkable rule, before running any model.
- Keep a held-out part that is never used for prompt tuning. Here, instructions tuned on twelve cases scored 100% on those, but only 6 of 12 runs were perfect on four new ones.
- Have a person check the expected answers. Half of those failures came from a wrong expected answer, not from the model.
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
- [Model comparison](https://docs.github.com/en/copilot/reference/ai-models/model-comparison)
- [Where models are hosted and what is kept](https://docs.github.com/en/copilot/reference/ai-models/model-hosting)
- [Foundry retirement dates](https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/model-retirement-schedule)
- [GitHub Copilot models and pricing](https://docs.github.com/en/copilot/reference/copilot-billing/models-and-pricing)
- [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices)
