# RPCMS Gen 2 — version pins

Every version here is **exact and immutable**. No floating tags, no `latest`,
no unpinned `0.0.0-develop`. Verified against Docker Hub and the OpenG2P Helm
index on **2026-11-13**; the verification commands are at the bottom.

---

## 1. Reference clones — read-only, never edited

Fetched into `refs/` by `./setup.sh --refs`, each in its own directory.
`setup.sh` holds the same SHAs: move a pin in both places.

| Repo | Branch | Commit SHA | Commit date |
|---|---|---|---|
| `OpenG2P/registry-platform` | `1.2` | `1c042e2f63dea3846c5c0afbee57d50302c9219e` | 2026-11-11 |
| `OpenG2P/farmer-registry` | `1.2` | `5287d13f3884de1ab0018561a5ff1e0069fc0864` | 2026-11-11 — **clone removed 19 Nov 2026** (never read again). The SHA stays here because §2 cites farmer-registry as the source of the `rc.700` pin; re-clone it at this SHA if that reasoning ever needs re-checking |
| `OpenG2P/pbms` | `4.0` | `032d6d7c961f73da2b4cac3589cd612c6d867cfd` | 2026-11-02 |
| `OpenG2P/pbms-connectors` | `develop` | `7449cbfac3239083c7f6e285cbc9e7b8b2c9bba5` | 2026-11-10 |

Restore any of them exactly:

```bash
git -C refs/<repo> fetch origin && git -C refs/<repo> checkout <sha>
```

## 2. Registry — `1.2.2-rc.700`  *(decided by the user, 2026-11-13)*

```
RP_VERSION = 1.2.2-rc.700
```

Applies to every `rpcms-registry` Dockerfile base image and to the
`openg2p-registry` Helm dependency.

| Image (`docker.io/openg2p/…`) | Tag | On Docker Hub |
|---|---|---|
| `openg2p-registry-staff-api` | `1.2.2-rc.700` | verified |
| `openg2p-registry-partner-api` | `1.2.2-rc.700` | verified |
| `openg2p-registry-celery` | `1.2.2-rc.700` | verified |
| `openg2p-registry-db-seed` | `1.2.2-rc.700` | verified |
| `openg2p-registry-sanity-tests` | `1.2.2-rc.700` | verified |

| Chart | Version | Repository |
|---|---|---|
| `openg2p-registry` | `1.2.2-rc.700` | `https://openg2p.github.io/openg2p-helm` |

**Why rc.700 and not the released 1.2.1.** `farmer-registry` branch `1.2` — the
template this build is scaffolded from — pins `1.2.2-rc.700` in all five of its
Dockerfiles and in its `Chart.yaml`, and its own comment states the image and
chart "are pinned together and only moved deliberately". Tag `1.2.1` is dated
2026-09-04; branch `1.2` HEAD is 2026-11-11, **238 commits later**. Pinning
1.2.1 would put our extension on a base that upstream does not test the farmer
template against. `1.2.2-rc.700` is an rc by name but an immutable tag, so the
pin is exact.

Rejected alternatives, recorded so nobody re-opens them by accident:

| Candidate | Where it comes from | Why not |
|---|---|---|
| `1.2.1` | `registry-platform/1.2` `helm/openg2p-registry/values.yaml` (×8) | Released, but 238 commits behind the template. Deviates from farmer-registry |
| `1.2.0-rc.434` | `functional-testing/docker/docker-compose.gate.yaml` `x-rp-version` | **A dead anchor — declared, referenced nowhere.** The gate builds from local source instead. Not a real pin |
| `develop` / `1.3` | — | Excluded by the brief |

## 3. PBMS — `4.0.0-rc.22`  *(deviation from the reference, see below)*

```
PBMS_VERSION = 4.0.0-rc.22
```

| Image (`docker.io/openg2p/…`) | Tag | On Docker Hub |
|---|---|---|
| `openg2p-pbms-odoo-base` | `4.0.0-rc.22` | verified |
| `openg2p-pbms-celery-base` | `4.0.0-rc.22` | verified |
| `openg2p-pbms-staff-api-base` | `4.0.0-rc.22` | verified |

| Chart | Version | Repository |
|---|---|---|
| `openg2p-pbms-platform` | `4.0.0-rc.22` | `https://openg2p.github.io/openg2p-helm` |

> ### Deviation — flagged for the user to overturn
>
> `refs/pbms-connectors` on `develop` pins **`0.0.0-develop.22`** in all three
> Dockerfiles and in `helm/openg2p-pbms/Chart.yaml`. That is precisely the
> "unpinned `0.0.0-develop` placeholder" the brief forbids, so **our copy pins
> `4.0.0-rc.22` instead** — the release-named build of the same `.22` line, and
> the only `4.x` version of `openg2p-pbms-platform` published.
>
> Evidence they are the same build line, pushed the same day the `pbms` `4.0`
> branch HEAD was committed (2026-11-02):
>
> | Tag | `openg2p-pbms-odoo-base` digest | Pushed (UTC) |
> |---|---|---|
> | `0.0.0-develop.22` | `sha256:7dea2338c0bb…a43251` | 07:37 |
> | `4.0.0-rc.22` | `sha256:aed12aac6cec…529828` | 10:50 |
>
> The digests differ, so they are **not** byte-identical — `4.0.0-rc.22` is the
> later rebuild. If it misbehaves, falling back to `0.0.0-develop.22` is a
> one-command change and is still an exact pin.

### The lockstep rule — do not break it

`pbms-connectors` requires `PBMS_VERSION` in **every** `docker/*/Dockerfile` to
equal the `openg2p-pbms-platform` dependency `version:` in
`helm/openg2p-pbms/Chart.yaml`. Otherwise the images build FROM one platform
while the chart deploys another's templates.

```bash
# never edit the pins by hand
rpcms-pbms/scripts/bump-pbms-version.sh <new-version>
python -m pytest rpcms-pbms/test/test_pbms_pin_lockstep.py
```

## 4. Supporting images — from the reference gate compose

`refs/registry-platform/functional-testing/docker/docker-compose.gate.yaml`.
These are pulled, not built, and answer the brief's question about which repos
to add for Master Data Service, AWE and Keycloak: **none — they ship as images.**

| Service | Image |
|---|---|
| postgres | `postgres:16-alpine` |
| keycloak | `quay.io/keycloak/keycloak:24.0` |
| redis | `redis:7-alpine` |
| minio | `openg2p/minio:2023.12.23-debian-11-r2` |
| iam-staff-portal-api | `openg2p/iam-staff-portal-api:1.4.2` |
| master-data-api | `openg2p/master-data-api:1.1.3` |
| awe | `openg2p/openg2p-awe:1.2.2` |
| pm-partner-api | `openg2p/partner-management-partner-api:1.0.3` |
| pm-staff-api | `openg2p/partner-management-staff-portal-api:1.0.3` |
| consent-manager-api (×2) | `openg2p/consent-manager-api:1.0.2` |
| id-generator | `openg2p/openg2p-id-generator:1.1.2` |

Built from the local source tree at the pinned `registry-platform` SHA:
`staff-api`, `partner-api`, `celery-worker`, `celery-beat`, `db-seed`, `staff-ui`.

## 5. Local toolchain

| Tool | Pinned version | Notes |
|---|---|---|
| Helm | `v3.22.1` | `~/.local/bin/helm`, sha256 verified. Helm **3**, not the v4.3.1 latest — the 1.2 line targets Helm 3. Login shells only on `PATH` |
| Docker Engine | `29.9.0` | pre-existing |
| Docker Compose | `v5.6.0` | pre-existing |
| Python (registry work) | `3.11.18` | `~/odoo-dev/rpcms-venv311`; system Python is 3.14.4 and is **not** suitable |
| Node | `v22.21.1` | staff-ui builds use `node:20-alpine` inside Docker |
| PostgreSQL (host) | `18` | demo stacks use their own `postgres:16-alpine` in Docker |

## 6. How these were verified

```bash
# image tag exists
curl -s -o /dev/null -w '%{http_code}' \
  https://hub.docker.com/v2/repositories/openg2p/<image>/tags/<tag>      # 200

# image digest + push time
curl -s https://hub.docker.com/v2/repositories/openg2p/<image>/tags/<tag>

# chart version exists
curl -fsSL https://openg2p.github.io/openg2p-helm/index.yaml             # entries.<chart>[].version
```

Re-verify before any production handover: an rc tag can in principle be
re-pushed, and both registry and PBMS pins are rc tags.
