---
name: azure-observability
description: "Add or investigate logs, metrics and traces on Azure, including AI agents. Use for Application Insights, Azure Monitor, Log Analytics, KQL, alerts, OpenTelemetry and tracing model or tool calls."
metadata:
  last-verified: "2026-12-28"
---

# Observability on Azure

## Instrument

Use the **Microsoft OpenTelemetry Distro** for new Python, .NET and Node.js work. Services that already use the Azure Monitor distribution can stay on it. Never start both, and do not start new work on the older Application Insights SDKs.

```python
from microsoft.opentelemetry import use_microsoft_opentelemetry

# reads APPLICATIONINSIGHTS_CONNECTION_STRING
use_microsoft_opentelemetry(enable_azure_monitor=True, logger_name="app")
```

Call it before creating the web application. Give each service a clear `OTEL_SERVICE_NAME`.

## What to record

- **Requests:** rate, errors, duration.
- **Dependencies:** database, HTTP, queue.
- **AI calls:** model, tokens, duration, tool, outcome, estimated cost.
- **Business result:** did the user get what they came for?

The OpenTelemetry **GenAI conventions are still in development** and moved to their own repository in June 2026. Keep attribute names in one place, because they may change.

In Application Insights, **Investigate > Agents** shows agent runs, errors, models, tools and tokens, with links to the traces.

Prompts, answers and tool arguments can contain personal data and secrets. Leave content capture off by default. If you need it, limit access and retention.

## Alerts

Alert on what users feel: failed or slow requests and failed jobs. Each alert needs an owner and a next step. Delete alerts nobody acts on. Base alerts on metrics, because sampling drops traces and the logs that belong to them. Do not ping an app that should scale to zero.

## Useful queries

Slowest operations:

```kusto
requests
| where timestamp > ago(1h)
| summarize total = sum(itemCount), failures = sumif(itemCount, success == false), p95 = percentile(duration, 95) by name
| order by p95 desc
```

Everything in one request:

```kusto
union requests, dependencies, exceptions, traces
| where operation_Id == "<id>"
| order by timestamp asc
```

`itemCount` corrects for sampling; the percentile stays an estimate. These use Application Insights table names. In a Log Analytics workspace the tables are `AppRequests`, `AppDependencies`, `AppExceptions` and `AppTraces`, with different column names.

## Cost

Ingestion is usually the largest part. Sample traces, drop noisy logs, choose a cheaper table plan where the table allows it (`AppTraces` does, `AppRequests` does not; reading then costs money), set retention per table and add a daily cap as a safety net.

## Sources

- [Enable OpenTelemetry in Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-enable)
- [Monitor AI agents with Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/agents-view)
- [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai)
