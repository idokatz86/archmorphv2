---
name: supply-chain-security
description: "Protect dependencies, builds, GitHub Actions and releases. Use when adding packages, writing workflows, signing or verifying artifacts, producing an SBOM, or reviewing build security."
metadata:
  last-verified: "2026-12-28"
---

# Software supply chain security

## Adding a dependency

1. Is it needed? A few lines of code may be better.
2. Is it the real one? Check the name, publisher, source and age. AI models sometimes invent package names, and attackers register them.
3. Is it healthy: maintained, licensed suitably, few install scripts?
4. Commit the lockfile with hashes and install with `npm ci` or `uv sync --locked`.
5. Wait a few days before taking a brand-new release, except for a reviewed security fix. This lowers the risk; it proves nothing. Set `min-release-age=7` (days) in `.npmrc`, and `exclude-newer = "1 week"` under `[tool.uv]`.

Do not commit lockfiles that point to a private registry when the repository is public.

## GitHub Actions

- `permissions: {}` for the workflow, then grant per job.
- Pin third-party actions to a full commit hash, with the version in a comment, or use an Actions dependency lockfile. Pin container base images by digest.
- Give pull request jobs a read-only token and no secrets. GitHub does this for forks; for other pull requests you must set it.
- Never run pull request code from `pull_request_target` or `workflow_run`.
- Public repositories block `pull_request_target` by default since 2 December 2026. Prefer `pull_request`, or `workflow_run` for a trusted follow-up step, before adding an exception.
- Pass titles, branch names and other user text through environment variables, never directly into a script.
- Set `persist-credentials: false` on checkout.
- Use OpenID Connect for cloud access instead of stored keys. Repositories created after 15 July 2026 use a subject with fixed owner and repository numbers. Read the exact prefix with `gh api repos/OWNER/REPO/actions/oidc/customization/sub`.
- Build in one job without cloud access and deploy in another. `id-token: write` covers every step of a job, so signing in late does not keep build scripts away from the cloud. A build inside Docker does not see the token unless you pass it in.

## Releases

- Build once on a clean hosted runner. Promote by digest, not by tag.
- Produce signed provenance and an SBOM (CycloneDX or SPDX), then **verify them at deployment**. Check the digest, the signer's identity and the issuer. A valid signature by a stranger protects nothing.
- Turn on immutable releases. Publish npm packages with trusted publishing instead of a token.
- Use the SLSA 1.2 Build track for the build and its Source track for how changes enter the repository.

## Triage

Order by: known to be exploited (CISA KEV), likelihood (EPSS), reachable in your code, exposed, then severity. Record why something is not affected.

A leaked secret is compromised. Revoke it first, then remove it.

## Sources

- [SLSA 1.2](https://slsa.dev/spec/v1.2/)
- [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)
- [pull_request_target blocked by default](https://github.blog/changelog/2026-11-02-pull_request_target-blocked-by-default-december-2/)
- [Dependency cooldowns in uv](https://docs.astral.sh/uv/concepts/resolution/#dependency-cooldowns) and [npm](https://docs.npmjs.com/cli/v11/using-npm/config/#min-release-age)
- [GitHub OIDC subjects](https://docs.github.com/en/actions/reference/security/oidc#immutable-subject-claims)
- [Immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)
- [npm trusted publishing](https://docs.npmjs.com/trusted-publishers/)
- [Verifying with cosign](https://docs.sigstore.dev/cosign/verifying/verify/)
- [CISA known exploited vulnerabilities](https://www.cisa.gov/known-exploited-vulnerabilities-catalog)
- [EPSS](https://www.first.org/epss/)
