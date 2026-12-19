# CI/CD

Two GitHub Actions workflows live in `.github/workflows/`.

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | pull requests, `workflow_call`, manual | ruff lint, pytest + coverage, Vite build, Docker build + `/healthz` smoke test, Trivy report |
| `cd.yml` | push to `main`, tags `v*.*.*`, manual | runs `ci.yml`, then publishes a multi-arch (amd64/arm64) image to `ghcr.io/<owner>/bug-triage` with provenance and SBOM; on tags also creates a GitHub Release |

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

## Secrets

None needed. Publishing uses the built-in `GITHUB_TOKEN`; tests mock every LLM call. Add `OPENAI_API_KEY` as a repository or environment secret only when you add a deploy step that needs it.

## Recommended repo settings

- Branch protection on `main`: require the `Lint (ruff)`, `Test (pytest, Python 3.12)`, `Frontend build (Vite)` and `Docker build and smoke test` checks.
- Make Trivy blocking by setting `exit-code: "1"` in `ci.yml`.
