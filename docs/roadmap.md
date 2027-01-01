# Roadmap

31 December 2026 to 22 March 2027. This replaces the plan of 28 December. New are the main feature, the goal (people find a broken promise, not only something new) and the dates to stop: outside use moves from 31 January to 15 February, and the exam from 22 February to 1 March. The end date stays.

## Direction

Archmorph is **the design review you can prove, for systems that AI agents will use**.

Drawing from text, moving between clouds, Terraform files and prices exist in other products. Showing what an agent can reach exists for agents that already run. We do not compete there.

## The main feature: promises

A person writes down what must always be true for a system. Archmorph proves it, or shows exactly how it breaks, and finds the smallest repair.

> "A support agent that is tricked can never send customer data outside."
> "Losing one zone never stops the checkout."
> "Nobody changes a payment without a person who approves."

For each promise there are three answers, and never a score:

| Answer | What the person sees |
|---|---|
| **Holds** | The paths that were checked, and the facts that the proof relies on |
| **Broken** | The shortest way to break it, step by step, on the picture |
| **Cannot tell** | The one fact that is missing, and where to add it |

For a broken promise it offers at most three small repairs. **A repair is only shown when every other promise still holds and the system can still do its work.** So closing an attack path cannot quietly cause an outage, and more resilience cannot quietly open a door.

That last sentence is the heart of it. Security checks, failure tests and rules for agents exist in separate tools. In a search on 31 December we found none that checks them together on one design, before it is built, and repairs without breaking the others. That is a search, not a proof, so we look again before each step.

Rules for this feature:

- The answer comes from code, never from an AI model. A model may only turn a sentence into a promise, and the person confirms it.
- A proof is about the design as we know it, and says so. It is no proof about the running system.
- A second program, written separately, must agree on random systems, as it does for failures today.

## Steps

| Step | Dates | Outcome | Done when |
|---|---|---|---|
| 0. Safe | to 4 January | Others can use the preview without risk for the owner | The use of the AI model has a daily limit that survives a restart. The four open web tasks are finished |
| 1. Prove or break | to 18 January | A person states a promise and sees that it holds, how it breaks, or what is missing | Three kinds of promise work: "never reaches", "keeps working without", "only with approval". 30 systems with known answers are right, and a second program agrees on 1,000 random ones |
| 2. Smallest repair | to 1 February | A broken promise comes with a repair that breaks nothing else | At most three repairs, each checked against all promises. When it finds none, it says so and what it tried. It only says that promises contradict each other when that is proven |
| 3. Real rights of agents | to 15 February | Promises use what Terraform really allows, not only the lines in the picture | Read, write and send rights are read for one agent platform on AWS and one on Azure. A person can mark a part as sensitive, open to outsiders or a way out. What is not read is reported |
| 4. Guard | to 1 March | A change that breaks a promise is caught before it is merged | Promises live in a file next to the Terraform. A GitHub check comments only when an answer changes. Coding agents can ask the same question through MCP |
| 5. Outside proof | to 22 March | People who did not build it trust the answers | The exam result is public, with our mistakes. Five watched sessions are finished |

Each step is useful without the next one.

### The first people it is for: solution engineers

Decided on 1 January 2027. A solution engineer must show a customer that a design does what was agreed, before anyone builds it. So promises are also **the technical proof in a sale**: the success criteria of a proof of concept, written as sentences that hold, are broken, or cannot be told yet.

This adds no new product, only three things in the steps above:

1. **Step 1:** the decision report lists the promises with their answers, so it can go to the customer meeting (#158).
2. **Step 2:** a promise can have a note of who asked for it and when, so the report reads like the agreed criteria.
3. **Step 5:** at least two of the five watched sessions are with solution engineers, on a made-up or cleared design.

We looked at Opine, Avoma and Replicated on 1 January, on their public pages only. They help with the deal, the meeting and the installation. None of them says that it checks a design. Opine is the closest, so we look again at each step.

We do not build meeting notes, a CRM, buyer portals or an installer. Taking requirements from such tools comes later, if people ask for it.

## Goal

By 22 March 2027, at least three of five outside platform architects find a broken promise in their own design that they did not know about, and at least one comes back with another design within 14 days. Someone who did not build Archmorph judges what is correct.

Few people use Archmorph yet. More features cannot fix that; correct answers and real people can.

## When to stop

- **18 January:** if a blind comparison with similar products does not show that people trust our answers more, the direction is wrong. Talk before step 2.
- **1 February:** if more than half of the answers on real designs are "cannot tell", do step 3 before anything else.
- **15 February:** if outside people still may not use it, only safety and correct answers continue.
- **1 March:** if the exam below is not passed, no sessions. Fix the answers and set one new date.
- **22 March:** if the goal is missed, stop or change direction. Do not add features to rescue it.

A promise that is said to hold and does not is worse than any missing feature. One such case in the exam stops the plan until it is understood.

## The exam

- 24 synthetic systems, eight for each cloud, with three promises each: 72 answers. A third of the systems have AI agents.
- Someone who did not write the code writes the right answers first: holds, broken with the shortest path, or cannot tell with the missing fact.
- 16 systems are for practice. Eight stay secret until the exam and are used once.
- An answer is right when the result is right, and so is its reason: a shortest path for "broken", the missing fact for "cannot tell".
- Passed means: at least 22 of the 24 secret answers are right, and no wrong "holds" in any of the 72.

## Already there

Correct links and zones, corrections by people, 81 comparisons with proof, a decision report, designs from a wish, agent parts with real products, and a test of what an attacker reaches. Promises are built on these.

Known defects:

1. Terraform and pictures disagree on the direction of a link, for example around a load balancer. Solved (#127).
2. A load balancer in two zones counts as failed when one zone fails. Solved for a design that says what its links mean (#121), and for Terraform (#127).
3. Links through `locals` disappear without a warning. Solved (#91).
4. `West Europe` and `westeurope` count as two places. Solved (#105).
5. A firewall rule that is opened to the internet is reported as "no change". Solved (#122).
6. A MySQL database becomes PostgreSQL, with a warning. Solved (#125).

## Later, only if the goal is met

- Terraform that passes `terraform validate`, for one narrow case
- Regions from pictures and text (#76)
- Google Cloud in step 3
- A public launch

## Not now

- **Prices, traffic simulators, live accounts, migration:** others are ahead, or there are no trustworthy numbers.
- **More kinds of diagrams, accounts, sharing:** they do not help to prove anything.
- **Rare Terraform syntax (#37):** only when someone's file needs it. Anything unread must be reported.
- **A2A:** kept as it is. On 22 March we decide whether to remove it.

## What we look at every two weeks

1. **Correct answers:** wrong "holds" (must be zero), the exam result, and the share of "cannot tell".
2. **People:** architects booked, watched, who learned something, who came back.
3. **Flow:** age of the oldest open work and the share of changes that had to be redone.
