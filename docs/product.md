# Product

## Why v2

Archmorph v1 translated an AWS or GCP diagram into Azure mappings, Terraform and documents. Cloud vendors now ship their own migration agents (Azure Catalyst, AWS Transform, Google Cloud Modernize), each built to move you onto that vendor's cloud. V2 is the neutral place to think: one live model of a system that you can reshape in any direction and test before you build.

What makes it different is **promises**: a person says what must always be true, such as "a tricked agent can never send customer data outside", and Archmorph proves it, shows how it breaks, or says what it does not know. This is planned; see [the roadmap](roadmap.md).

## Who it is for

Cloud and platform architects who must decide how a system should change and defend that decision.

## The four actions

### Capture

Inputs: diagram image, Terraform, repository, plain text. Output: one typed graph. Every node and connection records where it came from and whether it was **observed**, **inferred**, **stated by the user** or **proposed by Archmorph**.

Someone without a system can say what they want, such as "an agent platform on Azure that reaches our data centre". Archmorph then proposes a design, with the reason for each part, what it assumed, and up to four questions that would really change it. An answer or a sentence changes the design and keeps the rest. The proposal is a normal graph, so every other action works on it.

### Morph

Produces variants of the graph, such as another cloud, serverless, cheaper, or agent-ready. Variants are compared side by side on cost, risk and effort.

### Stress

Runs scenarios against the graph: region loss, traffic growth, attack paths, cost targets. Numbers are calculated from the graph. The model explains them and proposes fixes; it never invents them.

### Ship

Exports Terraform, decision records and a report, or opens a pull request. Nothing is labelled valid until the real tool has checked it.

## Headline demo

Take an ordinary three-tier application and make it **agent-ready**: agent identities, a tool gateway, sandboxed execution, memory, human approvals, tracing and cost limits.

## Not in v2

- Deploying to customer subscriptions
- Storing cloud credentials or scanning live accounts
- Galleries, chat rooms, billing

## Honesty rules

1. Show the evidence for every claim.
2. Say "unsupported" for a service the catalog does not cover. Do not guess a mapping.
3. State when two services are not equivalent.
4. Label estimates as estimates, with date, region and assumptions.
