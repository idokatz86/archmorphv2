---
name: azure-container-apps
description: "Host, secure and deploy apps on Azure Container Apps. Use for sign-in, scale to zero, cost, managed identity, GitHub Actions deployment, health probes, rollback and environments that cannot be created."
metadata:
  last-verified: "2026-12-28"
---

# Azure Container Apps

## Sign-in

- Built-in sign-in works with Entra ID, GitHub, Google, Facebook, X and any OpenID Connect provider. It runs before your code.
- **Signing in is not permission.** GitHub and Google accept every account. Check the person in your code, and refuse when the identity header is missing or appears twice.
- Azure sets `X-MS-CLIENT-PRINCIPAL-ID` and removes it from outside requests. Trust it only behind Container Apps.
- For Entra, require assignment on the enterprise application. Company rules can still block the sign-in.
- Put the check live **before** you open the door. A changed sign-in setting reaches running copies gradually.
- Coding tools and other programs cannot follow a browser sign-in. They need tokens.

## Scale and cost

- Zero copies cost nothing for processing, but the first visitor waits. One idle copy with half a CPU and 1 GiB costs roughly USD 10 a month, more while it works.
- The default rule adds a copy at 10 requests at the same time. Long model calls need a lower number or a queue.
- Limits kept in memory apply to one copy, not to the whole app.

## Deploy

- GitHub Actions signs in with a federated managed identity. Match the exact subject of the repository.
- Give that identity only three things: push to the registry, update this app, assign the app's identity.
- Deploy by digest. After the update, check the live app and go back by itself if the check fails.
- **Not every old version is safe to return to.** One without the access check lets everyone in.
- Set startup, readiness and liveness probes. The check needs an address that works without sign-in.

## When creation fails

`ManagedEnvironmentCapacityHeavyUsageError` means that the region is full. Delete the failed environment and use another region. The registry, identities and AI account can stay where they are. An environment inside your own network also needs a network and subnet in the new region, and a check that it still reaches everything it uses.

## Sources

- [Authentication](https://learn.microsoft.com/en-us/azure/container-apps/authentication)
- [Scaling](https://learn.microsoft.com/en-us/azure/container-apps/scale-app)
- [Health probes](https://learn.microsoft.com/en-us/azure/container-apps/health-probes)
- [Pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/)
- [GitHub OIDC](https://docs.github.com/en/actions/reference/security/oidc)
