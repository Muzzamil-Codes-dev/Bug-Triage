# CI/CD

Two GitHub Actions workflows live in `.github/workflows/`.

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | pull requests, `workflow_call`, manual | ruff lint, pytest + coverage, Vite build, Docker build + `/healthz` smoke test, Trivy report |
| `cd.yml` | push to `main`, tags `v*.*.*`, manual | runs `ci.yml`, then publishes a multi-arch (amd64/arm64) image to `ghcr.io/<owner>/bug-triage` with provenance and SBOM; on `main` also deploys that commit to Render; on tags also creates a GitHub Release |

## Image tags

| Event | Tags |
|---|---|
| push to `main` | `edge`, `sha-<short>` |
| tag `v1.2.3` | `1.2.3`, `1.2`, `1`, `latest`, `sha-<short>` |

## Releasing

```bash
git tag v1.0.0
git push origin v1.0.0
```

## Pulling the image

```bash
docker pull ghcr.io/muzzamil-codes-dev/bug-triage:latest
docker run --rm -p 8080:8000 -e OPENAI_API_KEY=sk-... ghcr.io/muzzamil-codes-dev/bug-triage:latest
```

The package is private until you make it public (GitHub profile -> Packages -> bug-triage -> Package settings).

## Deploying to Render

Pushes to `main` publish `sha-<short>`, then the `deploy` job calls a Render deploy hook with `imgURL=<image>:sha-<short>`, so Render runs exactly the commit that passed CI. Until the secret below exists the job logs a warning and skips, so nothing breaks.

One-time setup:

1. In GitHub, make the `bug-triage` package public (Packages -> bug-triage -> Package settings -> Change visibility). The repo is public and the image holds no secrets, so Render needs no registry credentials. For a private package, add a GitHub token with `read:packages` under Render's Workspace Settings -> Container Registry Credentials.
2. In Render, create a **Web Service** from an **existing image**: `ghcr.io/muzzamil-codes-dev/bug-triage:edge`.
3. Service settings:
   - Environment variables: `OPENAI_API_KEY` (your key), `PORT=8000`.
   - Health Check Path: `/healthz`.
   - Optional persistent disk, mount path `/app/data` (needs a paid plan). Without a disk, saved triages and the LLM cache are lost on every deploy.
4. Copy the service's **Deploy Hook** URL (Settings -> Deploy Hook) into a GitHub secret named `RENDER_DEPLOY_HOOK_URL`. Treat it like a password.
5. Optional: set a repository variable `RENDER_APP_URL` (for example `https://bug-triage.onrender.com`) to enable the post-deploy `/healthz` check.

Notes:

- The hook returns as soon as the deploy starts. The `/healthz` check can pass against the previous version until Render switches traffic.
- Render runs `linux/amd64` only; the published manifest includes it.
- Not verified yet: the container runs as UID 10001, and I could not confirm that a Render disk mount is writable by that user. If `/app/data` gives "permission denied" or SQLite cannot open its database, that is the cause.
- For a manual approval gate, add required reviewers to the `production` environment (Settings -> Environments).

## Secrets

| Name | Kind | Needed for |
|---|---|---|
| `GITHUB_TOKEN` | built in | publishing to GHCR |
| `RENDER_DEPLOY_HOOK_URL` | secret | deploy job |
| `RENDER_APP_URL` | variable, optional | post-deploy health check |

Tests mock every LLM call, so CI needs no OpenAI key. `OPENAI_API_KEY` lives in Render only.

## Recommended repo settings

- Branch protection on `main`: require the `Lint (ruff)`, `Test (pytest, Python 3.12)`, `Frontend build (Vite)` and `Docker build and smoke test` checks.
- Make Trivy blocking by setting `exit-code: "1"` in `ci.yml`.
