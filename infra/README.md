# Infrastructure

Private preview, in resource group `rg-archmorph-v2`. Azure asks for a GitHub sign-in, and the app then lets in only listed accounts, because model calls cost money.

| File | Creates |
|---|---|
| `model.bicep` | The AI model (GPT-6.2 Sol, Sweden Central, processed in the EU) and a monthly budget alert |
| `app.bicep` | The container app, its registry, logs, and two identities: one for the app, one for deploying |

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

## Setting it up again

1. Deploy `model.bicep`.
2. Create a GitHub App with no permissions, no webhook and the callback address `https://HOST/.auth/login/github/callback`. Create a client secret.
3. Deploy `app.bicep`. The first time, leave out `image`: the app is public for a moment before sign-in is turned on, so only the placeholder page may be there. Check that a private browser window gets the sign-in page before you deploy Archmorph itself.

```bash
az deployment group create -g rg-archmorph-v2 -f infra/app.bicep \
  -p modelAccount=ACCOUNT signInClientId=CLIENT_ID signInClientSecret=SECRET allowedUserIds='["13540648"]' githubSubject=SUBJECT image=IMAGE
```

Without `image`, the app goes back to a placeholder page until the next deployment. `SUBJECT` is the `sub_claim_prefix` from `gh api repos/OWNER/REPO/actions/oidc/customization/sub`, followed by `:environment:production`.
