---
name: azure-observability
description: "Add or investigate logs, metrics and traces on Azure, including AI agents. Use for Application Insights, Azure Monitor, Log Analytics, KQL, alerts, OpenTelemetry and tracing model or tool calls."
metadata:
  last-verified: "2026-12-27"
---

# Observability on Azure

## Instrument

Use OpenTelemetry with the Azure Monitor distribution. Do not start new work on the older Application Insights SDKs.

```python
from azure.monitor.opentelemetry import configure_azure_monitor

configure_azure_monitor()  # reads APPLICATIONINSIGHTS_CONNECTION_STRING
```

Call it before creating the web application. Give each service a clear `OTEL_SERVICE_NAME`.

## What to record

- **Requests:** rate, errors, duration.
- **Dependencies:** database, HTTP, queue.
- **AI calls:** model, tokens, duration, tool, outcome, estimated cost.
- **Business result:** did the user get what they came for?

The OpenTelemetry **GenAI conventions are still in development** and moved to their own repository in June 2026. Keep attribute names in one place, because they may change.

Prompts, answers and tool arguments can contain personal data and secrets. Leave content capture off by default. If you need it, limit access and retention.

## Alerts

Alert on what users feel: failed or slow requests and failed jobs. Each alert needs an owner and a next step. Delete alerts nobody acts on.

## Useful queries

Slowest operations:

```kusto
requests
| where timestamp > ago(1h)
| summarize count(), failures = countif(success == false), p95 = percentile(duration, 95) by name
| order by p95 desc
```

Everything in one request:

```kusto
union requests, dependencies, exceptions, traces
| where operation_Id == "<id>"
| order by timestamp asc
```

These use Application Insights table names. In a Log Analytics workspace the tables are `AppRequests`, `AppDependencies`, `AppExceptions` and `AppTraces`, with different column names.

## Cost

Ingestion is usually the largest part. Sample traces, drop noisy logs, choose a cheaper table plan for rarely read data, set retention per table and add a daily cap as a safety net.

## Sources

- [Enable OpenTelemetry in Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-enable)
- [Monitor AI agents with Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/agents-view)
- [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai)
