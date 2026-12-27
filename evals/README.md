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

The first four cases cover capture, failure of one resource and which resources the catalog cannot map to another cloud. That is a check of the catalog, not migration advice. The answers were drafted by an AI assistant before the features existed, and still need the owner's review. Four small cases show that the basics are right. They do not measure quality on real systems. Evidence is checked loosely: the cited line must mention the resource, but the exact line is not recorded yet.

One answer was changed after seeing a result, so please check it first: in `mixed-and-unclear`, a storage account is now expected to be unsupported when moving to AWS. The reason is the same as for a resource group or a Service Bus namespace: it is a wrapper, and the container inside it is what maps to a bucket. The other view is that people expect a storage account to become S3.
