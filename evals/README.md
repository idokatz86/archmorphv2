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

The first four cases cover capture and failure of one resource. The answers were drafted by an AI assistant before the features existed, and still need the owner's review. Four small cases show that the basics are right. They do not measure quality on real systems.
