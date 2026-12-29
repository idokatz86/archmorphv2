# Roadmap

28 December 2026 to 22 March 2027. Nineteen specialist agents gave advice, one set the priorities and one planned the sprints. The defects named here were reproduced first.

## Goal

By 22 March 2027, at least three of five outside platform architects learn something new and correct about their own Terraform, and at least one comes back with another design within 14 days. Someone who did not build Archmorph judges what is correct.

Nobody uses Archmorph yet. More features cannot fix that; correct answers and real people can.

## Now, to 31 January

| Outcome | Done when |
|---|---|
| Safe to keep online | A hostile 1 MB file is refused or finished within 2 seconds. Model calls have a daily limit. Files that control access and spending need a person |
| Correct answers | Each known defect below has a passing test. The same system gives the same answers from Terraform and from a picture |
| New look | All three design steps are merged and the owner is happy with them on a laptop and a phone |
| Honest catalog | All 81 comparisons are checked against vendor documents. Done on 29 December; the proof is in `evals/catalog/` |
| First reactions | Two architects have seen a sample report that was checked by hand |

Known defects:

1. Terraform and pictures disagree on the direction of a link, for example around a load balancer. Solved (#127).
2. A load balancer in two zones counts as failed when one zone fails. Solved for a design that says what its links mean (#121), and for Terraform (#127).
3. Links through `locals` disappear without a warning. Solved (#91).
4. `West Europe` and `westeurope` count as two places. Solved (#105).
5. A firewall rule that is opened to the internet is reported as "no change". Solved (#122).
6. A MySQL database becomes PostgreSQL, with a warning. Solved (#125).

## Next, 1 February to 22 March

| Outcome | Done when |
|---|---|
| People can correct a misread design | A person fixes a part, link or direction, the tests run again, and the fix is marked "stated" |
| Independent exam | At least 90% of 24 systems are right. Eight stay secret until the exam |
| Decision report | One file that opens in any browser without a connection. The conclusion comes first, then one question for each section: what stops, what a change improves, what is unknown. Every claim has a numbered source. Done on 29 December; what is left is the sample that a person checks |
| Five watched sessions | All five are finished by 5 March |

## Later, only if the goal is met

- Terraform that passes `terraform validate`, for one narrow case
- Reading a folder or repository, also through a local MCP server
- Regions from pictures and text (#76)
- GitHub Copilot SDK as an option for local use
- A public launch

## Not now

- **Cost and traffic simulators:** there are no trustworthy numbers to calculate with.
- **Terraform ready to deploy, accounts, storage, sharing, prices:** nobody has asked.
- **Rare Terraform syntax (#37):** only when someone's file needs it. Anything unread must be reported.
- **A2A:** kept as it is. On 22 March we decide whether to remove it.

## Sprints

Two weeks each, with one outcome. At most six issues are ready, two agents work at once, and only one of them works in `web/`. About 30% of each sprint stays free for fixes.

| Sprint | Dates | Outcome | Work |
|---|---|---|---|
| 1 | 29 Dec to 11 Jan | The preview is safe to keep online | Design step 1 and 2, hostile Terraform, daily model limit, protected files, MCP chain, links through `locals`, meaning of links agreed |
| 2 | 12 to 25 Jan | Answers are correct | Meaning of links used in every test, zones, locations, changed settings, MySQL, catalog errors, sample report, design step 3 |
| 3 | 26 Jan to 8 Feb | People can correct a misread design | Rename, change type, add, remove and reverse links, size limit, first 16 exam systems |
| 4 | 9 to 22 Feb | The exam is passed | Practice on 16 systems, exam on 8 secret ones, fixes, decision report |
| 5 | 23 Feb to 8 Mar | Five architects have used it | Watched sessions, only fixes that block a session |
| 6 | 9 to 22 Mar | We know whether to continue | Top findings, who came back, decision |

## When to stop

- **31 January:** if outside people may not use it yet, only safety, correct answers and the new look continue.
- **22 February:** if the exam is below 90%, no sessions with the product. Fix the answers and set one new date.
- **22 March:** if the goal is missed, stop or change direction. Do not add features to rescue it.

## What we look at every two weeks

1. **Correct answers:** defects closed out of seven, then the exam result.
2. **People:** architects booked, watched, who learned something, who came back.
3. **Flow:** age of the oldest open work and the share of changes that had to be redone.
