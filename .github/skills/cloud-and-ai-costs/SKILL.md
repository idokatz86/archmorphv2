---
name: cloud-and-ai-costs
description: "Estimate and control the cost of cloud services, AI models and coding agents. Use for architecture estimates, token budgets, cost per task, pricing decisions and finding waste."
metadata:
  last-verified: "2026-12-28"
---

# Cloud and AI costs

## Every estimate states

Date, region, currency, list or negotiated price, quantities, assumptions, a range, and what is left out. A retail estimate is not a quote or a bill.

Get prices from the source. Never quote one from memory.

| Source | Notes |
|---|---|
| Azure Retail Prices API | Public, no sign-in |
| AWS Price List API | Needs AWS credentials for the query API |
| Google Cloud Billing Catalog API | Needs an API key or sign-in |

Match the exact meter: region, tier, unit and commitment. The first search result is often wrong.

## Costs people forget

Data transfer, NAT and private endpoints, log ingestion and retention, idle non-production systems, zone redundancy, backups, support plans, security add-ons and minimum charges.

Example: Azure Container Apps charges about USD 0.10 per hour for environment management, about USD 73 a month, with a dedicated plan, private endpoints or planned maintenance. These charges can add up.

## AI cost

```
cost per task = sum over all calls and attempts of
  (new input + cache writes + cache reads + output, each x its price per million / 1,000,000)
  + tools and hosting
```

- Reasoning tokens are normally billed as output. Check each provider.
- Agents resend their context on each step, so cost grows quickly with the number of steps.
- Measure cost per **successful** task, including failures, retries, judges and human correction.

To reduce it, in order: remove calls, trim context, keep the start of the prompt stable for caching, use a smaller model for easy steps, use batch processing when nobody is waiting, limit steps and output.

Check the evaluation score after each change.

## Coding agents

GitHub AI credits cost USD 0.01 each. Usage depends on model and tokens. Track credits per merged change, including abandoned attempts. A budget set to stop at its limit blocks further paid use; budgets for a single user always stop.

## Limits

Set budget alerts at several levels, plus hard caps per user, per task and per day in the application. Cloud budget alerts report spending late and normally do not stop it.

A speed limit is not a spending limit. 60,000 tokens a minute of a USD 2.40 / 12 model can cost several hundred dollars a day. Count in the application, keep the count across restarts, and switch the feature off at the limit.

## Sources

- [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices)
- [AWS Price List](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/price-changes.html)
- [GitHub budgets](https://docs.github.com/en/billing/how-tos/set-up-budgets)
- [Azure Container Apps pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/)
- [FinOps for AI](https://www.finops.org/wg/finops-for-ai-overview/)
- [GitHub Copilot models and pricing](https://docs.github.com/en/copilot/reference/copilot-billing/models-and-pricing)
