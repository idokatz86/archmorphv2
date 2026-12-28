---
name: ai-regulation
description: "Check which AI rules may apply and when, mainly the EU AI Act. Use for AI product launches, transparency notices, risk classification, customer questions about AI compliance, and contract terms."
metadata:
  last-verified: "2026-12-28"
---

# AI regulation

This supports a conversation with qualified counsel. It is not legal advice.

## Classify first

1. **Where** are the users and the people affected?
2. **What role** do you have: provider, deployer, importer or distributor?
3. **What is it used for?** The use decides the risk class more than the technology.
4. **Prohibited, high-risk, transparency duty or minimal?**

## EU AI Act dates

The Digital Omnibus on AI was published on 24 July 2026 and changed the timetable.

| Date | What applies |
|---|---|
| 2 February 2025 | Prohibited practices and AI literacy. Two more prohibitions since 2 December 2026 |
| 2 August 2026 | Article 50. Providers: tell people that they interact with AI, and mark generated content so that machines can read it. Deployers: disclose deepfakes and some public-interest text |
| 2 December 2026 | Machine-readable marking of AI-generated content for systems already on the market before 2 August 2026 |
| 2 August 2027 | General-purpose models placed on the market before 2 August 2025 must comply |
| 2 December 2027 | High-risk uses listed in Annex III |
| 2 August 2028 | High-risk AI in products regulated under Annex I |

Older material shows August 2026 for high-risk systems. That is out of date.

- **Open source is not exempt** from the rules on prohibited, high-risk and Article 50 systems.
- The Commission adopted guidelines on Article 50 on 20 July 2026. The code of practice on marking AI content was finished on 10 June 2026 and is voluntary.
- Whether marking applies to structured data that a model extracted from an upload is an open question for a lawyer.

## Practical steps for most software products

- Say clearly when people are dealing with AI and when content is generated.
- Keep an inventory: purpose, model, data, owner, risk class and reasoning.
- Record evaluations, known limits and changes.
- Provide human oversight where decisions affect people.
- Check supplier terms on training, retention, location and indemnity. "We store nothing" is not the whole truth if the model provider may keep flagged requests for review. Say so before the upload.
- Reassess when the purpose changes. A new use can move you into high risk.

## Other rules

GDPR applies wherever its conditions are met; impact assessments and the rules on automated decisions depend on the case.

**Israel:** Amendment 13 to the Privacy Protection Law has applied since 14 August 2025. The authority also has guidance on AI and consent. Work done in the course of a job can belong to the employer, so clear a side project in writing first.

**California:** SB 1001 covers bots that mislead in sales and elections. AB 2013 requires developers of generative AI to publish information about training data since 1 January 2026.

Many countries, US states and sectors have their own rules. Research them for the actual case; this skill does not cover them.

## Sources

- [EU AI Act as amended](https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:02024R1689-20260727)
- [Article 50](https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-50), [Article 2](https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-2) and [Article 113](https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-113)
- [Guidelines on Article 50](https://digital-strategy.ec.europa.eu/en/library/guidelines-transparency-obligations-providers-and-deployers-ai-systems)
- [Code of practice on marking](https://digital-strategy.ec.europa.eu/en/policies/code-practice-ai-generated-content)
- [Azure: what is kept](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/openai/data-privacy)
- [Israel: Amendment 13](https://www.gov.il/he/pages/sguide_tikon13_professional_new)
- [European Parliament: Digital Omnibus on AI](https://www.europarl.europa.eu/legislative-train/package-digital-package/file-digital-omnibus-on-ai)
- [Mayer Brown summary, July 2026](https://www.mayerbrown.com/en/insights/publications/2026/07/eu-ai-act-news-digital-omnibus-on-ai-new-guidance-on-risk-classification-gpai-and-transparency-obligations)
