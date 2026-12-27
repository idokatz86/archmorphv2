---
name: supply-chain-security
description: "Protect dependencies, builds, GitHub Actions and releases. Use when adding packages, writing workflows, signing or verifying artifacts, producing an SBOM, or reviewing build security."
metadata:
  last-verified: "2026-12-27"
---

# Software supply chain security

## Adding a dependency

1. Is it needed? A few lines of code may be better.
2. Is it the real one? Check the name, publisher, source and age. AI models sometimes invent package names, and attackers register them.
3. Is it healthy: maintained, licensed suitably, few install scripts?
4. Commit the lockfile with hashes and install with `npm ci` or `uv sync --locked`.
5. Wait a few days before taking a brand-new release, except for a security fix. Most malicious releases are found quickly.

Do not commit lockfiles that point to a private registry when the repository is public.

## GitHub Actions

- `permissions: {}` for the workflow, then grant per job.
- Pin third-party actions to a full commit hash, with the version in a comment.
- Pull request jobs get a read-only token and no secrets.
- Never run pull request code from `pull_request_target` or `workflow_run`.
- Public repositories block `pull_request_target` by default since 2 December 2026. Prefer `pull_request`, or `workflow_run` for a trusted follow-up step, before adding an exception.
- Pass titles, branch names and other user text through environment variables, never directly into a script.
- Set `persist-credentials: false` on checkout.
- Use OpenID Connect for cloud access instead of stored keys.

## Releases

- Build once on a clean hosted runner. Promote by digest, not by tag.
- Produce signed provenance and an SBOM (CycloneDX or SPDX), then **verify them at deployment**. Unverified signatures protect nothing.
- Use the SLSA 1.2 Build track for the build and its Source track for how changes enter the repository.

## Triage

Order by: known to be exploited (CISA KEV), likelihood (EPSS), reachable in your code, exposed, then severity. Record why something is not affected.

A leaked secret is compromised. Revoke it first, then remove it.

## Sources

- [SLSA 1.2](https://slsa.dev/spec/v1.2/)
- [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)
- [pull_request_target blocked by default](https://github.blog/changelog/2026-11-02-pull_request_target-blocked-by-default-december-2/)
- [CISA known exploited vulnerabilities](https://www.cisa.gov/known-exploited-vulnerabilities-catalog)
- [EPSS](https://www.first.org/epss/)
