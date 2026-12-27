---
name: azure-postgres
description: "Design, secure and run Azure Database for PostgreSQL flexible server. Use for sizing, Entra ID sign-in, managed identity, migrations, pgvector, connection limits, upgrades and slow queries."
metadata:
  last-verified: "2026-12-27"
---

# Azure Database for PostgreSQL

## Starting choices

- **Version 18** for new servers. 19 was in preview when checked. Versions 11 to 13 are in extended support, so plan upgrades.
- **Burstable** for development and light use. **General Purpose** for steady production load.
- **Zone-redundant high availability** when the recovery target needs it. It is a second server, so expect roughly double the compute cost.

## Sign in without passwords

1. Enable Microsoft Entra authentication and set an Entra administrator. Turn password authentication off when nothing needs it.
2. Give the application a managed identity.
3. As the Entra administrator, connected to the `postgres` database, create its role:

```sql
SELECT * FROM pgaadauth_create_principal('<identity-name>', false, false);
```

4. Grant only what it needs, in the application database.
5. The application requests a token for `https://ossrdbms-aad.database.windows.net/.default` and uses it as the password.

Tokens expire. Fetch a fresh one for each **new** connection instead of saving it in a connection string. Use a separate identity for migrations, so the application cannot change the schema.

## Connections

Small servers allow few connections. Total = pool size x processes x instances, and it must stay below the limit with room for administration. Use the built-in PgBouncer where the tier supports it. Always require TLS and verify the certificate.

## Schema changes

Expand, migrate, contract: add the new structure, move the data in batches, switch the code, remove the old structure later. Create indexes with `CONCURRENTLY`. Set `lock_timeout` so that a migration fails instead of blocking everyone.

## One database for more

- **JSONB** for flexible attributes. Use real columns for anything you filter or join on.
- **Queue:** `SELECT ... FOR UPDATE SKIP LOCKED`.
- **Vectors:** `pgvector`, enabled through the `azure.extensions` setting. Start with exact search; add an index when it becomes too slow, then measure recall.
- **Graphs:** node and edge tables with recursive queries handle modest graphs well.

## Slow queries

Find them with `pg_stat_statements`. Read `EXPLAIN (ANALYZE, BUFFERS)`. Look for wrong row estimates, large scans and sorts on disk. `ANALYZE` really runs the statement, so wrap writes in a transaction and roll back.

## Recovery

Set backup retention and **practise a restore**. Point-in-time restore creates a new server, so rehearse the switch as well.

## Sources

- [Supported versions](https://learn.microsoft.com/en-us/azure/postgresql/configure-maintain/concepts-supported-versions)
- [Version policy](https://learn.microsoft.com/en-us/azure/postgresql/configure-maintain/concepts-version-policy)
- [Microsoft Entra authentication](https://learn.microsoft.com/en-us/azure/postgresql/security/security-entra-configure)
