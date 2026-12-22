# 02 — Containers, networks, volumes and `run.sh`

Everything runs in Docker on one machine, as **three Compose projects** that
share one network.

## 1. The three Compose projects

| Project name | Compose file | Who wrote it | Brings up |
|---|---|---|---|
| `func-gate-rp` | `dev/ref-stack/registry-platform/functional-testing/docker/docker-compose.gate.yaml` | **OpenG2P upstream** (the platform's functional-test "gate") | The shared platform: Postgres, Keycloak, IAM, Master Data, AWE, MinIO, Redis, id-generator, Partner Management, Consent Manager |
| `refugee-registry` | `refugee-registry/docker-compose.yaml` | **Us** | The registry with our extension (staff API, partner API, celery worker + beat), the four mocks, and — behind a profile — our staff UI |
| `refugee-pbms` | `refugee-registry/docker-compose.pbms.yaml` | **Us** | The real PBMS: its own Postgres and Redis, Odoo, staff API, celery worker + beat |

The platform gate *also* defines its own `staff-api`, `partner-api`,
`celery-*` and `staff-ui` (the reference registry). **Those are stopped** and
replaced by ours. That is the trick that makes the platform's UI serve RPCMS:
see §3 Aliases.

## 2. Every container

Ports are `host → container`. "internal" means reachable only on the Docker
network, by service name.

### 2.1 Platform (`func-gate-rp`) — upstream images, unchanged

| Container | Image | Port | What it is for in RPCMS |
|---|---|---|---|
| `func-gate-rp-postgres-1` | `postgres:16-alpine` | **15432** → 5432 | Holds `refugee_registry`, `master_data`, `awe`, `keycloak`, `iam_service` and more (03 §1) |
| `func-gate-rp-keycloak-1` | `keycloak:24.0` | **8080** and **18080** → 8080 | Login. Realm `staff`, client `registry-staff-portal`, user `admin/admin` |
| `func-gate-rp-iam-staff-portal-api-1` | `iam-staff-portal-api:1.4.2` | 18081 | Starts the OIDC login transaction for the UI; resolves permissions |
| `func-gate-rp-master-data-api-1` | `master-data-api:1.1.3` | internal | Serves locations and code lists (`/attributes/get_attribute_values`) to the UI's dropdowns |
| `func-gate-rp-awe-1` | `openg2p-awe:1.2.2` | internal :8000 | **Approval Workflow Engine.** Every finalized submission and change request becomes an approval request here |
| `func-gate-rp-minio-1` | `openg2p/minio` | internal :9000 | Document store (uploads, exports) |
| `func-gate-rp-redis-1` | `redis:7-alpine` | internal | Registry celery broker; IAM session cache |
| `func-gate-rp-id-generator-1` | `openg2p-id-generator:1.1.2` | internal | Not used by RPCMS (we set our own IDs; 04 §id_generator) |
| `func-gate-rp-pm-partner-api-1`, `pm-staff-api-1` | `partner-management-*:1.0.3` | 18090, 18091 | Platform partner-management (signing keys for the partner API). Not used by RPCMS flows |
| `func-gate-rp-consent-manager-api-1`, `-partner-api-1` | `consent-manager-api:1.0.2` | 18092, 18093 | Platform consent manager. Not used by RPCMS flows |
| `func-gate-rp-staff-api-1`, `-partner-api-1`, `-celery-*-1`, `-staff-ui-1` | the reference registry | — | **Stopped on purpose.** Ours replace them |

### 2.2 Registry (`refugee-registry`) — built by us

| Container | Image (built from) | Port | Role |
|---|---|---|---|
| `refugee-registry-staff-api` | `refugee-registry-staff-api:local` ← `docker/staff-api/Dockerfile` | **18082** | The registry's staff API **with our extension**. Network alias `staff-api` |
| `refugee-registry-partner-api` | `…partner-api:local` ← `docker/partner-api/Dockerfile` | 18083 | Partner-facing API (signed requests from external systems). Alias `partner-api`. Not used by RPCMS flows |
| `refugee-registry-celery` | `…celery:local` ← `docker/celery/Dockerfile` | — | **Celery worker**, queue `registry_worker_queue`. Writes approved submissions into the register tables and runs our `post_ingest` hooks |
| `refugee-registry-celery-beat` | same image | — | **Celery beat.** Scans for work every 20–60 s and enqueues it. Without it, approved submissions are never ingested |
| `refugee-mock-progres` | `refugee-mocks:local` ← `mocks/Dockerfile` | 18101 | MOCK UNHCR ProGres v4 |
| `refugee-mock-ursb` | same | 18102 | MOCK Uganda Registration Services Bureau |
| `refugee-mock-ngo-bureau` | same | 18103 | MOCK NGO Bureau |
| `refugee-mock-ugpass` | same | 18104 | MOCK UGPass (signing) — running, not called by any flow |
| `refugee-registry-staff-ui` | `…staff-ui:local` ← `.ui-build/Dockerfile` (09) | **3000** | The staff portal UI **with the RPCMS import screens**. Profile `ui` — only `./run.sh ui` starts it |

### 2.3 PBMS (`refugee-pbms`) — upstream base images + our fork

| Container | Image (built from) | Port | Role |
|---|---|---|---|
| `refugee-pbms-postgres` | `postgres:16-alpine` | **15433** | Databases `pbms` (Odoo) and `pbms_bgtask` (worker). Init script `docker/pbms/init-db.sql` creates role `pbms_user` |
| `refugee-pbms-redis` | `redis:7-alpine` | internal | PBMS celery broker |
| `refugee-pbms-odoo-init` | `busybox:1.36` | — | One-shot: `chown 101:101` on the Odoo volume. Exits 0 — that is normal |
| `refugee-pbms-odoo` | `refugee-pbms-odoo:local` ← `rpcms-pbms/docker/odoo/Dockerfile` | **18069** | PBMS back office (Odoo 17) **with our four addons** |
| `refugee-pbms-staff-api` | `refugee-pbms-staff-api:local` ← `rpcms-pbms/docker/staff-portal-api/Dockerfile` | 18070 | PBMS bg-task API, **with our registry adapter installed** |
| `refugee-pbms-celery-worker` | `refugee-pbms-celery:local` ← `rpcms-pbms/docker/celery/Dockerfile` | — | Evaluates eligibility and entitlements **against the registry database**, via our adapter |
| `refugee-pbms-celery-beat` | same image | — | Polls the Odoo table `g2p_beneficiary_list` every 5 s for queued work |

### 2.4 Not RPCMS

`postgres` (postgres:17.6), every `opencrvs-*` container and every `medisync_*`
volume belong to other projects on this machine. Ignore them; do not remove them.

## 3. Networks and the alias trick

| Network | Members | Why |
|---|---|---|
| `func-gate-rp_default` | Every platform container, **and** every RPCMS container except PBMS's Redis and beat | The shared network. Created by the platform project; the other two projects join it as `external: true` (`PLATFORM_NETWORK`) |
| `refugee-pbms_pbms` | The PBMS containers only | PBMS's private network (its Redis lives only here) |
| `refugee-pbms_default` | only `refugee-pbms-odoo-init` (one-shot, exited) | Compose's default network for the PBMS project; the init container declares no network, so it lands here |
| `rpcms-mocks_default` | nobody | Leftover from an earlier layout. Empty |

**Aliases — how the platform UI ends up serving RPCMS.** The platform's UI is
configured with `BACKEND_API_URL=http://staff-api:8000`. Our
`refugee-registry-staff-api` joins `func-gate-rp_default` with
`aliases: [staff-api]`. With the platform's own `staff-api` stopped, the name
`staff-api` resolves to ours — so the UI, the AWE callback URL
(`http://staff-api:8000/awe/webhooks/decision`) and anything else that says
`staff-api` talks to RPCMS with no config change. Same for `partner-api`.
**If the platform's own staff-api is ever started again, both answer to the
same name and requests split between them unpredictably.**

Which containers reach across:

* `refugee-pbms-odoo`, `-staff-api`, `-celery-worker` and `-postgres` are on
  **both** networks: PBMS reads the registry database (`postgres` host) and the
  registry reads PBMS's (`refugee-pbms-postgres` host). See 08.
* `refugee-pbms-celery-beat` is on `pbms` only: it touches nothing outside PBMS.

## 4. Volumes — read this before cleaning Docker

| Data | Volume | Kind |
|---|---|---|
| **Registry DB, Master Data, AWE, Keycloak users** (everything in the platform Postgres) | `7f0a3aa6afbe…` mounted at `/var/lib/postgresql/data` in `func-gate-rp-postgres-1` | **Anonymous** |
| MinIO documents | two anonymous volumes on `func-gate-rp-minio-1` | Anonymous |
| **PBMS databases** | `rpcms-pbms_pbms_pgdata` | Named |
| PBMS Odoo filestore | `rpcms-pbms_pbms_odoo_data` | Named |

* **Never `docker volume prune`.** An anonymous volume looks like garbage and is
  exactly where the registry lives.
* `rpcms-pbms_pbms_pgdata` is **live** PBMS data despite the `rpcms-` prefix
  (the name is kept so an existing Odoo install is reused).
* **Never run the platform's `run-compose-gate.sh` again.** It starts with
  `docker compose down -v`, which deletes the volumes. `run.sh` only calls it on
  the very first run, when the Postgres container does not exist at all.

## 5. Images: what is ours and what is upstream

Every image we build is a **thin layer over a pinned upstream base**:

| Our image | `FROM` | What we add |
|---|---|---|
| `refugee-registry-staff-api:local` | `openg2p/openg2p-registry-staff-api:1.2.2-rc.700` | `pip install refugee-extension/`; `ENV REGISTRY_EXTENSION_MODULE=openg2p_registry_refugee_extension` |
| `refugee-registry-partner-api:local` | `openg2p/openg2p-registry-partner-api:1.2.2-rc.700` | same |
| `refugee-registry-celery:local` | `openg2p/openg2p-registry-celery:1.2.2-rc.700` | same |
| `refugee-pbms-odoo:local` | `openg2p/openg2p-pbms-odoo-base:4.0.0-rc.22` | copies the four addons into `/opt/odoo/extraaddons/pbms-extensions/` |
| `refugee-pbms-staff-api:local` | `openg2p/openg2p-pbms-staff-api-base:4.0.0-rc.22` | `pip install` the registry adapter |
| `refugee-pbms-celery:local` | `openg2p/openg2p-pbms-celery-base:4.0.0-rc.22` | `pip install` the registry adapter |
| `refugee-mocks:local` | `python:3.11-slim` | the mocks (pinned `fastapi`, `uvicorn`, `pydantic`, `cryptography`) |
| `refugee-registry-staff-ui:local` | built from source (`node:20-alpine`) | platform UI + our overlay (09) |

`docker/db-seed/Dockerfile` exists for the Helm deployment path only; nothing
local builds it (and it would fail — see 12 §Inconsistencies).

**Rebuilding is required after a code change.** The registry images *copy* the
extension in. Edit a `.py` file and the running container still has the old
one until you rebuild:

```bash
cd refugee-registry
docker compose -f docker-compose.yaml build staff-api celery
docker compose -f docker-compose.yaml up -d staff-api celery celery-beat
```

The test suite is the exception: `./run.sh test` mounts the source live.

## 6. `run.sh`, function by function

`refugee-registry/run.sh` is the only entry point an operator needs. Variables
at the top: `PLATFORM_DIR` (default `../dev/ref-stack/registry-platform`),
`PLATFORM_PROJECT=func-gate-rp`, `GATE` (the gate compose file),
`PG=func-gate-rp-postgres-1`, `DB=refugee_registry`, `MD` (the register metadata
SQL folder).

### `./run.sh` / `./run.sh start` → `start()`

| Step | Function | What it does | If it fails |
|---|---|---|---|
| 1 | `platform_up` | If `func-gate-rp-postgres-1` is running: nothing. If it exists but is stopped: `docker compose -p func-gate-rp -f $GATE start` (**data kept**). If it does not exist: runs the platform's `run-compose-gate.sh` once to create the stack | `docker logs func-gate-rp-postgres-1` |
| 2 | `db_up` | `CREATE DATABASE refugee_registry OWNER registry_user` if missing; `CREATE EXTENSION pg_trgm` (backs the search index) | |
| 3 | `seed_master_data` | Copies `seed/master_data.sql` into the Postgres container and runs it as `master_data_user` against `master_data`. Idempotent upsert of locations and the `SECTOR` / `ASSISTANCE_TYPE` code lists | Prints the location count |
| 4 | build loop | Builds `staff-api`, `partner-api`, `celery`, `mock-progres` **one at a time** (parallel builds exhaust the network on this machine) | |
| 5 | `pbms_up` | Builds the three PBMS images; starts the PBMS project. If a container's image is older than the one just built (`pbms_stale`), it is **recreated** — otherwise an addon edit is built but never loaded. Waits up to 6 min for `:18069/web/login` | `docker logs refugee-pbms-odoo` |
| 6 | `pbms_addon` | Over Odoo JSON-RPC as `admin/admin`: `update_list`, then install-or-upgrade **`g2p_registry_type_addon` → `g2p_registry_addon` → `g2p_refugee_programme`** in that order; gives `admin` the PBMS roles (a fresh Odoo gives it none); then calls `g2p.refugee.location.rpcms_sync_from_master_data` and `g2p.program.definition.rpcms_publish_to_master_data` | "PBMS: addon X is not in the image" ⇒ rebuild `refugee-pbms-odoo` |
| 7 | compose up | `docker compose -f docker-compose.yaml up -d` (not the `ui` profile) | |
| 8 | wait | Polls `:18082/docs` for up to 3 min — the staff API **migrates on start** | `docker logs refugee-registry-staff-api` |
| 9 | `seed` | Applies the register metadata SQL (below) | |
| 10 | `seed_admin_user` | Runs the platform's `keycloak_seed.py` to give `admin/admin` the staff roles in realm `staff`; renames it "OPM Registry Administrator" | Log in as `func-ft-e2e` instead |
| 11 | UI | **Decided on the image, not on what is running.** If `refugee-registry-staff-ui:local` exists, the platform's UI is stopped and ours is started on :3000; otherwise the platform's is restarted. Either way the UI restarts, because it caches the staff-api address | 09 §Who owns port 3000 |
| 12 | `status` | Lists the containers and URLs, **says which UI is serving :3000** (and so whether the import screens are there), and warns if `/etc/hosts` lacks `127.0.0.1 keycloak` | |

### `./run.sh seed` → `seed()` (+ restart)

Applies, **in this order**, to `refugee_registry`:
`g2p_register_definitions → g2p_register_sections → g2p_register_schemas →
g2p_register_ui_tabs → g2p_register_ui_tab_sections → g2p_intake_form_definitions
→ g2p_intake_form_ui_tabs → g2p_intake_form_ui_tab_sections →
g2p_registry_languages`, then `meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql`.
Then applies `awe_meta_data/[0-9]*.sql` to the **separate `awe` database**.
Then **restarts the staff API**, because it caches form metadata in process.

Order matters: definitions declare a register, sections give it fields, the form
is what you type into. A form whose sections do not exist renders empty.

### The other commands

| Command | Function | What it does |
|---|---|---|
| `./run.sh stop` | inline | Stops all three projects (including the `ui` profile). **Data kept** |
| `./run.sh status` | `status` | Containers and URLs |
| `./run.sh pbms` | `pbms_up; pbms_addon` | PBMS only |
| `./run.sh seed-master-data` | `seed_master_data` | Master Data only |
| `./run.sh demo-seed` | `in_registry /s/demo_seed.py` | Demo dataset (11 §Scripts) |
| `./run.sh reset-demo [--yes \| --orphans]` | `in_registry /s/reset_demo.py`, then `scripts/setup_odk.py submissions` on the host | Dry run by default. A full reset also moves every ODK Central submission to Central's trash (`--orphans` leaves ODK alone) and keeps the ODK survey mapping template. A full reset ends with a **sweep**: every table in the registry DB outside its KEPT list is counted, and anything still holding rows is printed as a warning — so a reset that misses a table is visible at once instead of surfacing as stale rows on a screen days later |
| `./run.sh test` | `run_tests` | Registry test suite inside the staff-api image, source mounted read-only |
| `./run.sh import …` | `bulk_import` | The CSV import CLI (05 Trace F) |
| `./run.sh assign …` | `assignment` | Enrol registered households in programmes — several each, never the same benefit twice — and withdraw them with a reason; the partners serving each follow from its zone (05 Trace G). `overview`, `partners`, `locations`, `programmes`, `pool`, `to-programme`, `enrolled`, `withdraw`, `history` |
| `./run.sh ui` | `staff_ui` | Builds and starts our staff UI on :3000 (09) |

`in_registry` and `bulk_import` run a **throwaway container** from
`refugee-registry-staff-api:local` on the platform network, with `scripts/`
mounted at `/s` and the mock URLs in the environment — the extension, its
drivers and its connectors are all installed in that image.

## 7. URLs and logins

| URL | Login |
|---|---|
| http://localhost:3000 | Registry staff UI — `admin` / `admin` (needs `127.0.0.1 keycloak` in `/etc/hosts`) |
| http://localhost:18082/docs | Registry staff API (OpenAPI) |
| http://localhost:18069/web | PBMS Odoo — `admin` / `admin`, menu **Programs** |
| http://localhost:18070/docs | PBMS staff API |
| http://localhost:18101–18104/docs | the four mocks |
| `psql -h localhost -p 15432 -U postgres` | Platform Postgres (gate password `functest123`) |
| `psql -h localhost -p 15433 -U pbms_user pbms` | PBMS Postgres (`pbmspass`) |

These are fictional local-demo credentials, already present in the compose files.
