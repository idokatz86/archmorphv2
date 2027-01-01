# Architecture

Simple on purpose. Adding a service, database or framework needs an issue that explains why the current design cannot do the job.

This is the target design. The operations, the catalog, all four channels and two model roles (`capture` and `design`) exist. The database, Terraform validation and policy checks do not exist yet. Designs are saved as files on the person's computer.

```mermaid
flowchart LR
  web[Web app] --> ops
  rest[REST] --> ops
  mcp[MCP] --> ops
  a2a[A2A] --> ops
  ops[Operations<br/>capture, morph, stress, compare, ship, report] --> graph[(Graph<br/>PostgreSQL)]
  ops --> catalog[Capability catalog]
  ops --> models[Models by role]
  ops --> tools[Terraform, policy checks]
```

## Decisions

| Decision | Reason |
|---|---|
| One typed graph is the source of truth | Diagrams, cost, Terraform and reports cannot disagree |
| Services map to shared capabilities, then to a target cloud | Any-to-any without six separate translators |
| One set of operations behind four channels | No channel has its own business logic |
| One container, one PostgreSQL database | V1 grew to about 88,000 lines of backend code; v2 must stay understandable |
| Python, FastAPI, Pydantic; React, TypeScript, React Flow | Lets us port v1's mapping catalog and pricing code |
| Terraform first | One IaC language covers all three clouds |

## How a design is made from a wish

`POST /api/design` takes a wish and returns a graph with status `proposed`, plus a title, a summary, assumptions and questions. With `change` and `current` it changes a design. Decided on 30 December 2026, after the owner asked for "an agent factory on Azure with connectivity to on-premises" and got two grey boxes.

- **The model chooses, the catalog limits.** The model may only use types that the catalog knows for the named clouds, or our own types for what no cloud provides (`archmorph_on_premises`, `archmorph_external`, agent parts). So a design can be tested, moved and exported. An answer with anything else is refused.
- **Building blocks are newer than the model.** `server/src/archmorph/patterns.json` has current reference designs for each cloud: parts, links, rules and sources. The model gets the blocks of the named clouds and must follow them. Their claims are proven by quotes in `evals/catalog/evidence.json` and checked online each month, like the comparisons.
- **A block changes when a vendor changes.** Edit the block and its evidence, not the prompt.
- Azure is used when the wish names no cloud, and the design says so.
- **Code checks the answer.** `weaknesses` in `design.py` checks every design with fixed rules, without the model, and adds one sentence to `warnings` for each rule that it breaks, naming the parts. The design is never refused or changed because of them. The rules: a part without any link; an agent runtime that sends requests to the company's data centre or to a database without a gateway for agents (only straight or through a VPN or private line); a part in the company's data centre with nothing that connects the cloud to it; people or systems outside the cloud, including the company's data centre, that send requests straight to a database; no part that collects logs in a design of more than five parts. A rule speaks only when it is sure: a link of kind `unknown` never leads to a warning, and a Cosmos DB account is no database for the agent rule, because the agent platform of Azure keeps its own conversations in it.

## What a link means

Two parts can be linked for different reasons, and the reason decides what happens when one of them fails. Decided on 29 December 2026; the expected results are in `evals/links/`.

| Kind | Meaning | When the target fails | When the source fails |
|---|---|---|---|
| `needs` | The source cannot work without the target | The source fails | Nothing |
| `sends_to` | Requests go from source to target, such as from a load balancer to an app | The source is weakened, and fails when all its targets have failed | The target cannot be reached when all its senders have failed or cannot be reached. Otherwise it is weakened |
| `placed_in` | The source runs inside the target, such as a subnet | The source fails when all targets **of the same type** have failed. Otherwise it is weakened | Nothing |
| `unknown` | Something refers to something else, and we do not know why | The source is listed under "we cannot tell", and so is what needs it | Nothing |

- **A part that cannot be reached still works.** Other parts that call it directly are not affected. So reachability is calculated last and never changes who fails.
- **A queue, topic, stream or file storage keeps what it gets.** When a receiver stops, the messages wait and the sender does not notice. So for these sources, a `sends_to` target that fails changes nothing.
- When several results meet, the worst counts: failed, unreachable, weakened. A certain result counts before "we cannot tell".
- A weakened target weakens its source.
- Attackers and traffic follow `needs` and `sends_to`, never `placed_in`. What lies behind an `unknown` link is listed as possible.
- A load balancer, queue or topic with no `sends_to` link does not say where its requests go. Only then are the parts that need it listed as "may also receive this traffic".
- **The Terraform attribute decides, not only the two types.** `depends_on` orders the creation and says nothing about running, so it is `unknown`. Where Terraform points against the request, the link is turned around.
- A part that runs something and refers to a database, queue or other running part `needs` it. This is likely, not proven, so the kind is marked as inferred. Every other pair that the rules do not know is `unknown`.
- Every step of a route stays a part of its own, because each can fail. Only screens may shorten it.
- A design without kinds means `needs`, marked as inferred, so old designs work as before.

The Terraform rules are one table in `server/src/archmorph/link_rules.py`. A reference that only repeats a link with a kind between the same two parts adds no second link.

A person can turn a link around, remove it, add one and say what it means, in the panel of a part or by drawing on the canvas. The correction is kept beside the reading in the saved design (`linkCorrections`), marked as stated, and can be undone. Removed links stay there so they can be restored. The same link twice, a link from a part to itself, or a link past the limit of 5,000 is refused, also when a saved design is opened; a link from a part to itself that was read can still be removed. Before a change is saved, one sentence says what it changes. That sentence is the answer of the failure test on the changed graph, so the two always agree.

Identity and permissions have no kind yet. They need an analysis of their own. Until then a link to them is `needs`, marked as inferred, as in a design without kinds.

## Promises

`POST /api/promises/check`, and `check_promises` over MCP and A2A, take a graph and 1 to 20 promises: what must always be true. Code answers, never a model. Decided on 31 December 2026 in issue #150.

| Kind | Holds when |
|---|---|
| `never_reaches` | No part in `sources` reaches a part in `targets` |
| `only_with_approval` | Every way from `sources` to `targets` passes a person's approval (`archmorph_approval_step`) between them |
| `still_reaches` | A part in `sources` reaches each part in `targets`, also over an approval: what the system needs to do its work. Broken has no way |
| `never_carries_out` | No part in `sources` reaches both a part in `data` and a part in `exits`, such as a tricked agent that reads and sends away |
| `keeps_working` | The `parts` do not fail and stay reachable when the `loss` happens: a part, a zone, a region, or `any_zone`, each zone of the design one at a time, at most 12 zones |

- **Broken** gives the real, shortest way as IDs in order: two for `never_carries_out`, and for `keeps_working` the way from what was lost and whether the part fails or cannot be reached. A certain "broken" counts before "cannot tell". Certain means: whatever the `unknown` links mean. Such a link can also save a part, as one more receiver, place or sender, and then the answer is "cannot tell".
- **Cannot tell** names the link or part and the missing fact: a way only over an `unknown` link, or a part that matters, also only as a dependency, with no known zone or region. To find the worst case, such parts are tested as lost and every `unknown` link as `needs`, and also as `sends_to`, so a part that requests may come to only from lost parts may not be reached; every such fact that a stop rests on is named. An Azure zone is a number in a region, so `any_zone` loses each zone of each region, and a part in an Azure zone without a known region is "cannot tell". Zone numbers are taken to be those of one subscription. The loss of a zone or region that no part is known to be in is refused, because it may be a typing error, unless it is a region and a part that matters has no known region.
- A load balancer, queue or topic that is reached and has no `sends_to` link may pass requests to every part that needs it, so what lies behind is "cannot tell", as in the traffic test.
- A part that connects to a data centre, such as a VPN gateway, its connection or a private line, carries requests both ways. So for the reach kinds, each of its links may also be used the other way round, and what is only reached like that is "cannot tell". Without this, a design that links the connection to the gateway, but not the gateway to the connection, would say that nobody reaches the data centre.
- **Holds** in all other cases. It says how many parts and ways were checked, how many facts were guessed, and that links which were not read cannot be checked. A weakened part still works and is listed as weakened.
- The reach kinds use `follow_requests` and `keeps_working` uses `failure_causes`, the same analysis as `analyze_failure` with the step each part stops because of, so they and their ways follow "What a link means". A second check in the tests tries every way on 1,000 random small designs, and on 1,000 more for `keeps_working` with `needs` and `unknown` links. A third test takes 600 designs and gives each `unknown` link every meaning in turn: "holds" and "broken" must be right for all of them.

### Repairs

`POST /api/promises/repair`, and `repair_promise` over MCP and A2A, take the same graph and promises and the `promise_id` of a broken one, and return at most three repairs. Decided on 1 January 2027 in issue #152.

- A repair is one or two of these changes: an approval by a person on a link, a gateway for agents on a link, a second zone for a part in one zone that another part of the same cloud and region uses, or a removed link. An approval or gateway replaces the link by a new part and two links of the same kind; the new part takes the cloud, region and zones of the source. Everything new is `proposed`; the change is also listed as data, with one sentence to do and one that says what it costs.
- A repair is only returned when `check_promises` on the whole changed design says the promise holds and no other promise is worse: holds, then cannot tell, then broken. A design that the check refuses, or that has more parts or links than a design may have, is no repair.
- One change comes before two; among equals an approval, a gateway, a second zone, and a removed link last, those on the broken way first. A pair that contains a returned repair is left out, and so is a gateway that alone does not change the broken promise. Today no check treats a gateway on its own, so a gateway is never offered yet.
- The search stops after 2 seconds and then says that not everything was tried, with how many of all combinations were. Without a repair it says how many were tried and that a larger change may still work. It never says that promises contradict each other.
- A test checks every repair of 300 random small designs again with the slow check of the promise tests, and of 100 more with `keeps_working` when a part is lost. Each changed design must also be a valid design. The cost of removing a link describes only the direct links between the two parts, because another way between them may remain.

In the app, "Test" starts with promises. `web/src/promises.ts` holds the sentences, the fixed rules for ideas and the words for each step; `web/src/usePromises.ts` checks all promises again when the design that is shown changes, marks older answers as old and never uses a late one. A promise is saved with the design by the IDs of its parts, up to 20. When a part is gone, or the design has no such zone, that promise alone has no answer.

## Layout

| Path | Holds |
|---|---|
| `server/src/archmorph/` | API and operations |
| `web/src/` | Web app |
| `evals/cases/`, `evals/answers/`, `evals/links/` | Held-out architectures and their known answers |
| `evals/promises/` | Exam for promises, with an independent solver |
| `scripts/` | Repository automation |

## Models

Code asks for a **role**, never a model name. `server/src/archmorph/models.py` maps roles to deployments and settings.

## Trust boundaries

- Uploads, repository contents, catalog text, model output and tool descriptions are untrusted.
- Generated Terraform is text. The server validates it and never applies it.
- MCP and A2A are read-only by default. Writing anywhere, such as opening a pull request, needs explicit user consent.
