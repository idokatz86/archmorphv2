# Infrastructure

Private preview, in resource group `rg-archmorph-v2`. Reachable only from the listed addresses, because the app has no sign-in yet and model calls cost money.

| File | Creates |
|---|---|
| `model.bicep` | The AI model (GPT-6.2 Sol, Sweden Central, processed in the EU) and a monthly budget alert |
| `app.bicep` | The container app, its registry, logs, and two identities: one for the app, one for deploying |

There are no keys or passwords. The app and the deploy workflow sign in with managed identities.

## Everyday tasks

**Deploy:** `.github/workflows/deploy.yml` deploys `main` after CI passes. Set the repository variable `DEPLOY` to `off` to stop it.

**Allow another address:**

```bash
az containerapp ingress access-restriction set -n archmorph -g rg-archmorph-v2 \
  --rule-name NAME --ip-address ADDRESS/32 --action Allow
```

**Go back to an earlier version:** run `az containerapp update -n archmorph -g rg-archmorph-v2 --image REGISTRY/archmorph:COMMIT` with the commit of a version that worked.

**Remove everything:** `az group delete -n rg-archmorph-v2`

## Cost

About $5 a month for the registry. The app stops when nobody uses it. The model is paid per use, about $0.01 for a diagram. The budget sends email at $25 and $50 but does not stop spending.

Running `app.bicep` again resets the image unless you pass `image`, and the address list to `allowedIps`.
