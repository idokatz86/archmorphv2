# Evaluation set

Held-out architectures with known answers. They measure whether Archmorph is right, not just whether it runs.

- `cases/`: inputs, such as a diagram, Terraform or a description
- `answers/`: the expected services, connections, mappings and scenario results

Rules:

- Answers never come from the code or the model being tested. A person checks them.
- Cases cover AWS, Azure and GCP, plus unclear and unsupported inputs.
- Use synthetic systems only. No customer material.
- These files are protected. Product pull requests cannot change them.

Run them from `server/` with `uv run python ../evals/run.py`. CI runs them on every pull request.

The first four cases cover capture, failure of one resource and which resources the catalog cannot map to another cloud. That is a check of the catalog, not migration advice. The answers were drafted by an AI assistant before the features existed, and the owner approved them on 27 December 2026. Four small cases show that the basics are right. They do not measure quality on real systems.

`links/` holds small systems for the meaning of links, with the exact result. The rules are in [the architecture](../docs/architecture.md#what-a-link-means). Groups under `pending` are not built yet: they are printed as `todo` and do not fail. The lead removes a group from `pending` when it is right. The answers were written before the code, by the AI lead with the CTO agent, and checked with a separate small program. The owner has not reviewed them yet.

`random_failures.py` answers the failure question a second way, without sharing any code, and compares 1,000 random systems with the real test. If one differs, work out from the rules which of the two is wrong.

`catalog/evidence.json` has the vendor page and the exact sentence behind every fact in the catalog. `scripts/check_sources.py` compares it with the catalog on every pull request. Once a month it also opens each page, and an issue lists the sentences that are gone.

In `mixed-and-unclear`, a storage account is expected to be unsupported when moving to AWS, for the same reason as a resource group or a Service Bus namespace: it is a wrapper, and the container inside it is what maps to a bucket. The answer was changed after its first run, and the owner approved it on 27 December 2026.

The failure in the same case starts at `aws_instance.legacy` since 29 December 2026, which nothing refers to. Before, it started at `random_id.suffix` and expected the storage account to stop. A random name is used once, when the account is created, so that answer was wrong.
