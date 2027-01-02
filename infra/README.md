# Infrastructure

Private preview, in resource group `rg-archmorph-v2`. Azure asks for a GitHub sign-in, and the app then lets in only listed accounts, because model calls cost money.

| File | Creates |
|---|---|
| `model.bicep` | The AI model (GPT-6.2 Sol, Sweden Central, processed in the EU) and a monthly budget alert |
| `app.bicep` | The container app, its registry, logs, daily AI usage storage, and two identities: one for the app, one for deploying |

The app and the deploy workflow use managed identities, so there are no keys for Azure. The only secret is the one for GitHub sign-in, stored in the container app.

## Everyday tasks

**Deploy:** `.github/workflows/deploy.yml` deploys `main` after CI passes. Set the repository variable `DEPLOY` to `off` to stop it.

**Let someone in:** find their number with `gh api users/NAME --jq .id` and add it. Always list everyone, because this replaces the list:

```bash
az containerapp update -n archmorph -g rg-archmorph-v2 --set-env-vars ARCHMORPH_ALLOWED_USER_IDS=13540648,NUMBER
```

Any GitHub account can complete the sign-in, but the app refuses everyone who is not listed (`server/src/archmorph/access.py`). Never remove the variable from the preview: without it, everyone gets in.

**Use MCP or A2A on the preview:** this is not possible yet, because the sign-in needs a browser. Run Archmorph locally to use them.

**Go back to an earlier version:** run `az containerapp update -n archmorph -g rg-archmorph-v2 --image REGISTRY/archmorph:COMMIT` with the commit of a version that worked. Only use versions that contain `server/src/archmorph/access.py`. Older ones do not check who signed in, so every GitHub account would get in.

**Remove everything:** `az group delete -n rg-archmorph-v2`

## Cost

About $5 a month for the registry. The app stops when nobody uses it. The model is paid per use, about $0.01 for a diagram. The budget sends email at $25 and $50 but does not stop spending.

### Daily AI limit

The preview shares **600,000 tokens per UTC day**. At the design evaluation's roughly 8,000 input plus 2,600 output tokens per design, that's about 56 designs before allowing for other AI calls and reservation headroom. Reading Terraform and running architecture tests do not use this budget.

The owner must approve this infrastructure change and apply `app.bicep` to the existing preview before promoting the image that enforces the limit. Use the deployment command below with the **currently running image**, current model account, sign-in settings, GitHub OIDC subject, and full allow-list. Use an account that can create custom role definitions and role assignments; the image workflow identity cannot do this. Run a group deployment `what-if` with the same inputs first and check that it preserves the current app and sign-in configuration.

The template sets `ARCHMORPH_DAILY_TOKENS` and `ARCHMORPH_USAGE_BLOB`. The latter is a keyless HTTPS blob name prefix ending in `/usage/daily`. The app identity can read and write only blobs in that container. One small ledger per UTC day (`daily-YYYY-MM-DD.json`) includes calls and charged tokens. Azure lifecycle cleanup makes it eligible for deletion 30 days after its last write. Keep both settings in the preview: without `ARCHMORPH_USAGE_BLOB`, local calls are unlimited even if a token limit is set. When the blob address is set, both settings must be valid before a model call can run.

Before opening the preview, allow time for role propagation, then make one controlled AI request and verify the app logs a daily count and the ledger updates. In Azure, confirm that anonymous access and shared-key authorization are off and that the app identity's ledger role is scoped to the `usage` container. Bulk or concurrent reservations and requests with unknown billed usage (such as timeouts) can make the preview stop earlier. If the limit cannot be checked, paid calls are blocked. A rollback to a version that ignores these settings does not preserve the limit; do not reopen the preview on that version.

Change the limit with the `dailyTokens` deployment parameter, or update only the environment variable on the running app for an immediate adjustment. Keep `ARCHMORPH_USAGE_BLOB` unchanged so today's usage carries over. If you update just the environment variable, use the same value in the next template deployment:

```bash
az containerapp update -n archmorph -g rg-archmorph-v2 --set-env-vars ARCHMORPH_DAILY_TOKENS=600000
```

## Setting it up again

1. Deploy `model.bicep`.
2. Create a GitHub App with no permissions, no webhook and the callback address `https://HOST/.auth/login/github/callback`. Create a client secret.
3. Deploy `app.bicep`. The first time, leave out `image`: the app is public for a moment before sign-in is turned on, so only the placeholder page may be there. Check that a private browser window gets the sign-in page before you deploy Archmorph itself.

```bash
az deployment group create -g rg-archmorph-v2 -f infra/app.bicep \
  -p modelAccount=ACCOUNT signInClientId=CLIENT_ID signInClientSecret=SECRET allowedUserIds='["13540648"]' githubSubject=SUBJECT image=IMAGE
```

Without `image`, the app goes back to a placeholder page until the next deployment. `SUBJECT` is the `sub_claim_prefix` from `gh api repos/OWNER/REPO/actions/oidc/customization/sub`, followed by `:environment:production`.
