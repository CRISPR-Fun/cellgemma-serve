# Operations
**Status: template (fill the release log from the first deploy) · Dated 2026-12-07**

## Release log

| Date | Commit | CI run | Deploy run | Docker Hub tag | Digest | Live URL | Smoke | Notes |
|---|---|---|---|---|---|---|---|---|
| _first deploy_ | | | | | | | | |

(Each publish job prints: `Full reference: docker.io/mobasherbarsi/cellgemma-serve:<tag>@sha256:…`
— copy it here. Rollbacks use the previous row.)

## Daily checks (2 min, after any deploy)

```bash
curl -s https://cellgemma.serve.scilifelab.se/healthz              # {"status":"ok"}
curl -s https://cellgemma.serve.scilifelab.se/v1/info | head -c 200 # backend/precision/revision
```

Serve UI: dot menu → **Logs** (last 24 h) for the app; engine log lives on the volume at
`/home/data/data/logs/engine.log` (visible via the File Manager terminal).

## Capacity & cleanup

- Job data (screen vectors) grows on the volume: `/home/data/data/jobs/`. When the volume
  approaches 20 GB, delete old finished job dirs (keep `provenance.json` if you need it).
- `CELLGEMMA_MAX_ACTIVE_JOBS` (5) and the perturbation/replicate caps are the compute-abuse
  bound; the platform's per-app rate limiting (Serve UI, off by default) is the HTTP-abuse bound.
- Uploads: 90 MB in-app cap (under the 100 MB ingress limit) until the 2 GB raise lands.

## Rollback drill (required once, then annually or after any deploy-automation change)

1. Pick the previous tag from the release log.
2. `workflow_dispatch` → `image_tag: <old tag>` (or manual form edit).
3. Time it: target **< 15 min** from trigger to healthy live URL (cold start included).
4. Re-deploy forward to the newest tag; verify again.
5. Record both runs in the release log.

## Known sharp edges

- **Developing apps expire** (7 days) — never leave the app in Private/Project state.
- **Image must stay public forever** — do not make the repo private, do not delete old tags
  manually (the cleanup job owns that).
- **Serve form changes**: if the platform's settings form changes, `deploy.mjs` selectors
  (`input[name="image"]`, Update button) are a one-line fix; the manual fallback always works.
- **Model revision is pinned** (`6212145e0131d3744171739ea5232afc6aaa7c76`). Upgrading the
  model = new revision download + new upload + new image (provenance records the revision,
  so old results stay reproducible from their records).