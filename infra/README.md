# Infrastructure

Private preview, in resource group `rg-archmorph-v2`. Azure asks for a Microsoft sign-in before any request reaches the app, and only listed people get in, because model calls cost money.

| File | Creates |
|---|---|
| `model.bicep` | The AI model (GPT-6.2 Sol, Sweden Central, processed in the EU) and a monthly budget alert |
| `app.bicep` | The container app, its registry, logs, and two identities: one for the app, one for deploying |

There are no keys or passwords. The app and the deploy workflow sign in with managed identities.

## Everyday tasks

**Deploy:** `.github/workflows/deploy.yml` deploys `main` after CI passes. Set the repository variable `DEPLOY` to `off` to stop it.

**Let someone in:** both steps are needed. In Entra ID, open the enterprise application **Archmorph v2 preview** and assign the person under **Users and groups**. Then add their object ID to `allowedUserIds` and deploy `app.bicep` again.

**Use MCP or A2A on the preview:** clients must send an Entra access token for this app. This is not set up yet. Run Archmorph locally to use them.

**Go back to an earlier version:** run `az containerapp update -n archmorph -g rg-archmorph-v2 --image REGISTRY/archmorph:COMMIT` with the commit of a version that worked.

**Remove everything:** `az group delete -n rg-archmorph-v2`

## Cost

About $5 a month for the registry. The app stops when nobody uses it. The model is paid per use, about $0.01 for a diagram. The budget sends email at $25 and $50 but does not stop spending.

## Setting it up again

1. Deploy `model.bicep`.
2. Register an app in Entra ID: one tenant, ID tokens on, redirect address `https://HOST/.auth/login/aad/callback`. Require assignment and assign yourself. There is no client secret.
3. Deploy `app.bicep`. The first time, leave out `image`: the app is public for a moment before sign-in is turned on, so only the placeholder page may be there. Check that a private browser window gets the sign-in page before you deploy Archmorph itself.

```bash
az deployment group create -g rg-archmorph-v2 -f infra/app.bicep \
  -p modelAccount=ACCOUNT signInClientId=CLIENT_ID allowedUserIds='["OBJECT_ID"]' githubSubject=SUBJECT image=IMAGE
```

Without `image`, the app goes back to a placeholder page until the next deployment. `SUBJECT` is the `sub_claim_prefix` from `gh api repos/OWNER/REPO/actions/oidc/customization/sub`, followed by `:environment:production`.
