# RPCMS Gen 2 — work log

Append-only. Newest section at the bottom. Records what was run and what came back,
so a new session can resume without re-deriving anything.

---

## 2026-11-13 — Phase 0: read-only audit

**Scope:** inspect the machine only. No file created outside `docs/`, nothing
started, stopped, installed or deleted.

### Commands run (all read-only)

| Command | Result |
|---|---|
| `find ~ -iname '*rpcms*' …` | Gen 1 at `~/openG2P/RPCMS_Gen1`; runtime at `~/odoo-dev`; demo HTML in `~/Downloads` |
| `find … -iname '*workflow*'` + keyword grep | **`docs/rpcms-workflow.md` does not exist** on this machine |
| `git -C ~/openG2P/RPCMS_Gen1 status/log/rev-list` | 2 commits, 0 ahead / 0 behind origin; **47 uncommitted paths**; no stashes |
| `du -sh` over Gen 1 and `~/odoo-dev` | Gen 1 178 MB; `odoo-dev` ~2.3 GB (venvs 868 MB, odoo source 1.2 GB) |
| `docker ps -a`, `volume ls`, `images`, `system df` | 7 containers / 31 images / 18 volumes — **all OpenCRVS or MediSync, none RPCMS**; ~6.6 GB reclaimable |
| `docker inspect postgres` | The one running container is OpenCRVS (`events` DB, bind-mounted to `open-crvs/`). Not ours — do not touch |
| `psql -l` + `pg_database_size` | 5 Odoo DBs on native PG 18; 4 are RPCMS (40/28/28/28 MB), `odoo17_dev` is not |
| `psql -d <db> -tAc "… ir_module_module …"` | social_registry_demo 85 modules, pbms_demo 25, rpcms_m1_test 25, rpcms_registry_test 33 |
| `pgrep -af odoo-bin` | **No Odoo process running.** All DBs idle |
| `readlink` over `~/odoo-dev/rpcms-addons/*` | **All 5 symlinks broken** — point at `~/openG2P/RPCMS` (renamed to `RPCMS_Gen1`) |
| version checks: docker, compose, python, node, git, helm, kubectl, k3d, kind | Helm, kubectl, k3d, kind, minikube, skaffold **all absent**; the rest present |
| `free -h`, `df -h /`, `nproc` | 30 GB RAM (22 GB avail), 12 cores, **26 GB disk free (83 % used)** |
| `curl github.com`, Docker Hub | Both reachable |
| `systemctl --user`, `crontab -l` | No Gen 1 services or jobs |

### Key findings

1. `docs/rpcms-workflow.md` is missing. `~/Downloads/RPCMS-Refugee-Coordination-Demo 2.html`
   is a complete nine-step clickable prototype whose entities match the brief
   exactly; treated as the workflow source of record until told otherwise.
2. Gen 1 is a **native** Odoo install, not containerised. No Odoo image exists.
3. Gen 1 **cannot start as it stands** — the stale `~/openG2P/RPCMS` path is
   baked into the broken symlinks and both `config/*.local.conf` files.
4. `addons/rpcms_core` (~4,880 lines) is uncommitted and unpushed. It already
   implements the duplicate rule the Gen 2 brief specifies.
5. Helm/Kubernetes are unavailable: Phase 2 Helm overlays can be authored, not
   deployed, until Helm is installed.

**Output:** [`gen1-inventory.md`](gen1-inventory.md). **Status: STOP — awaiting decisions.**

---

## 2026-11-13 — Phase 0 answers, Phase 1 backup, Phase 2 start

### Decisions received
Gen 2 root = `~/openG2P/RPCM` (Q1) · install Helm (Q3) · prune images+cache only (Q4) ·
**user will supply the real `rpcms-workflow.md`** (Q5) — Phase 4 waits on it.

### Phase 1 — backup (COMPLETE)

Location: **`~/rpcms-gen1-backup-2026-11-13/`** — outside the project tree, outside any git repo. 97 MB, 17 files.

| Command | Result |
|---|---|
| `git bundle create … --all` | 50 MB. `git bundle verify` → **"The bundle records a complete history"** |
| `tar -czf … worktree.tar.gz` (excl. `.git`, `Gen-1 Modules`, `__pycache__`) | 36 MB — carries the 47 uncommitted paths |
| `pg_dump -Fc` × 4 | social_registry_demo 3.6 MB, pbms_demo 2.1 MB, rpcms_m1_test 1.9 MB, rpcms_registry_test 2.0 MB |
| `pg_restore --list` × 4 | 7240 / 4271 / 4271 / 4350 objects — all dumps readable |
| `tar` filestores from `~/odoo-dev/run/` | pbms + social-registry |
| copied | `config/*.local.conf` (mode 600), broken-symlink record, demo HTML, inventory |
| `sha256sum -c MANIFEST.sha256` | **17/17 OK** |

`RESTORE.md` written inside the backup. `odoo17_dev` and the OpenCRVS `events` DB
deliberately **not** backed up (out of scope).

### Docker prune — did LESS than estimated, honestly reported

`docker images -f dangling=true` → **0 images**. The 4.876 GB Docker reports as
reclaimable is *unused named* images (`medisync-*`, OpenCRVS), which only
`docker image prune -a` removes — more than was approved, so it was not done.

Ran `docker builder prune -f` only → **reclaimed 1.232 GB**. Disk 26 GB → **27 GB free (82 %)**.

### Helm installed

`helm v3.22.1` (not v4.3.1 — the 1.2 line targets the Helm 3 tooling).
Downloaded from get.helm.sh, **sha256sum verified OK**, installed to `~/.local/bin/helm`.
Caveat: only on `PATH` in a **login** shell; use the absolute path or `bash -lc`.

### Phase 2 step 1 — workspace created

`~/openG2P/RPCM/{refs,rpcms-registry,rpcms-pbms,dev/{mocks,compose,seed},docs}`

### Phase 2 — reference clones pinned (read-only)

| Repo | Branch | SHA | Commit date | Size |
|---|---|---|---|---|
| registry-platform | `1.2` | `1c042e2f63dea3846c5c0afbee57d50302c9219e` | 2026-11-11 | 24 MB |
| farmer-registry | `1.2` | `5287d13f3884de1ab0018561a5ff1e0069fc0864` | 2026-11-11 | 122 MB |
| pbms | `4.0` | `032d6d7c961f73da2b4cac3589cd612c6d867cfd` | 2026-11-02 | 46 MB |
| pbms-connectors | `develop` | `7449cbfac3239083c7f6e285cbc9e7b8b2c9bba5` | 2026-11-10 | 4.5 MB |

### Version verification (the brief said: verify, then ask)

**Docker Hub — both candidate tags exist for all five images**
(`openg2p-registry-{staff-api,partner-api,celery,db-seed,sanity-tests}`):
`1.2.1` = YES, `1.2.2-rc.700` = YES.

**Helm index** (`openg2p.github.io/openg2p-helm`, 91 charts, `openg2p-registry` 106 versions):
both `1.2.1` and `1.2.2-rc.700` present. `1.2.2-rc.700` is the newest 1.2.x there.
Note: farmer-registry's `Chart.yaml` comment claims this GitHub Pages index is
"frozen at pre-move versions" and that charts now come from an `openg2p/charts`
registry — **that comment is wrong**; `repository:` still points at the Pages
index and rc.700 is published there.

**Three different versions are in play across the pinned repos:**

| Source | Pins |
|---|---|
| `registry-platform` 1.2 — `helm/openg2p-registry/values.yaml` | image tag `1.2.1` |
| `farmer-registry` 1.2 — all 5 Dockerfiles + `Chart.yaml` dependency | `1.2.2-rc.700` |
| `registry-platform` 1.2 — `functional-testing/docker/docker-compose.gate.yaml` | `x-rp-version: "1.2.0-rc.434"` — **a dead anchor, referenced nowhere** |

**Tag `1.2.1` is 2026-09-04. Branch `1.2` HEAD is 2026-11-11 — 238 commits ahead.**
Those commits include register history (`write full record state into register
history`, `serve a version's section records from history`), cross-register
intake form submission, DCI endpoint path corrections, a `celery[redis]` extra
fix for kombu ≥ 5.7, and a breaking Helm default (`partner signature and consent
default to off`).

### The reference compose stack — 18 services

`functional-testing/docker/docker-compose.gate.yaml`, driven by `run-compose-gate.sh`.

Pulled: `postgres:16-alpine`, `quay.io/keycloak/keycloak:24.0`, `redis:7-alpine`,
`openg2p/minio:2023.12.23-debian-11-r2`, `iam-staff-portal-api:1.4.2`,
`master-data-api:1.1.3`, `openg2p-awe:1.2.2`,
`partner-management-{partner-api,staff-portal-api}:1.0.3`,
`consent-manager-api:1.0.2` (×2), `openg2p-id-generator:1.1.2`.

Built from the local source tree: `staff-api`, `partner-api`, `celery-worker`,
`celery-beat`, `db-seed`, `staff-ui`.

**This answers an open item in the brief:** Master Data Service, AWE and Keycloak
need no extra repo — the gate compose supplies them as published images.

**And it reframes the pin question:** the reference stack *builds registry-platform
from source* at our pinned SHA, so no published tag governs it. The tag choice
binds only **our own `rpcms-registry` Dockerfiles** (`FROM openg2p/openg2p-registry-*:<TAG>`).

**Status: STOP — awaiting the pin decision (Q2) before writing PINS.md.**

---

## 2026-11-13 — Phase 2 complete (steps 1–7)

### Step 3 — the 1.2 reference registry: **RUNNING**

First run **failed**: building the five platform images in parallel produced
`apk` I/O errors (`ERROR: isl26-0.26-r1: IO ERROR`, `Download failed because
not enough bytes were received (3.1 MB/3.9 MB)`) and `target db-seed: failed to
solve`. Building the same targets **one at a time** succeeded every time, so the
cause was build contention, not a broken Dockerfile.

Second run, with the images cached: **`[compose-gate] ALL PASSED`**, exit 0.

| | |
|---|---|
| Services running | **17** (+ `db-seed`, a run-to-completion job) |
| Verified | staff-ui `3000` → 307, staff-api `18082/docs` → 200, partner-api `18083`, keycloak `18080` → 302, iam `18081` |
| Also on | pm-partner `18090`, pm-staff `18091`, consent-manager `18092`/`18093`, postgres `15432` |
| DB | **40 `g2p_register*` tables** created in the `registry` database |
| Seeded | IAM login provider, IAM RBAC, keycloak users (`alex.carter`, `nina.patel`, `func-ft-e2e`), PM partner, CM binding |
| Cost | RAM ~12 GB in use with everything up; disk 27 GB → 20 GB |

Run from `dev/ref-stack/registry-platform` (a disposable clone at the pinned
SHA), **not** from `refs/` — the gate script writes a `.venv` into the repo it
runs from and that path is not git-ignored upstream. `refs/` verified clean
(`git status --porcelain` → 0 lines) after every step.

### Step 4 — `rpcms-registry/` scaffolded

Package `openg2p_registry_rpcms_extension`, modelled on `farmer-extension`.
Five registers, each with its register / history / intake-form model:
`RefugeeHousehold`, `NGOPartner`, `AssistanceLedger`, `SelfRelianceSurvey`,
`IdRenewalRequest`. No `HouseholdMember` — see D18.

* `UniqueConstraint("household_progres_id", "assistance_type", "cycle_code")`
  on `g2p_register_assistance_ledger`, register table only (D20).
* `DuplicateAssistanceCheckService` — the human-readable pre-check, which also
  reports unsynced rows and marks a clean result PROVISIONAL.
* `SelfRelianceScoreService` — clearly labelled placeholder, `placeholder-v0`,
  stamped on every row.
* Four thin Dockerfiles `FROM openg2p/openg2p-registry-*:1.2.2-rc.700`.
* Helm overlay `openg2p-rpcms-registry`.

Verified:

| Check | Result |
|---|---|
| `compileall` over the package | OK |
| `helm dependency build` | **downloaded `openg2p-registry-1.2.2-rc.700.tgz`** — the pin resolves |
| `helm lint` | 1 chart linted, **0 failed** (only "icon is recommended") |
| `helm template` | **39 resources rendered**, exit 0 |
| `pytest test/test_rp_pin_lockstep.py` | **4 passed** |
| seed SQL parsed by Postgres | syntax valid (only "relation does not exist" in a scratch DB) |

### Step 5 — `rpcms-pbms/` with the `refugee_household` register

Copy of `pbms-connectors` (git history removed), `refs/pbms-connectors` left
clean. All five "Adding a register" steps followed:

1. `G2PRegistryType.REFUGEE_HOUSEHOLD` in **both** enum copies + `MODEL_MAPPING`
2. `computations/refugee_household.py` (`RefugeeHouseholdDB`/`DCI`), model,
   schema, `_summary` reuse, and the `(DB, DCI)` pair in `registers.py`
3. `global.registers.refugee_household` + two `REGISTRY_ADAPTERS_*` env lines
4. a register block in `questions.own.yaml`
5. `g2p.register.refugee_households` in `g2p_registry_addon`, with a view and ACLs

Pin moved to `4.0.0-rc.22` with the repo's own `scripts/bump-pbms-version.sh`,
which independently verified the version in the Helm index **and** on Docker Hub.

| Check | Result |
|---|---|
| `pytest test/` baseline before changes | 26 passed |
| `pytest test/` after (incl. `test_register_config.py`) | **29 passed** |
| View field names vs model | 22 used, **0 missing** |

### Step 6 — local PBMS: **RUNNING, without G2P Bridge**

`dev/compose/docker-compose.pbms.yaml` is ours (pbms ships no compose).
**Three real problems found and fixed:**

1. **The base images are not sufficient.** `openg2p/openg2p-pbms-*-base` do not
   contain `openg2p_bg_task_registry_adapters`; staff-api and celery both died
   with `ModuleNotFoundError`. That module is added by *this* repo's
   Dockerfiles. Fixed by building and running `rpcms-pbms-*:local`.
2. **Volume ownership.** Odoo runs as uid 101, Docker creates named volumes
   root-owned → `mkdir: cannot create directory '/bitnami/odoo/data':
   Permission denied`. Fixed with a one-shot `pbms-odoo-init` chown service.
3. **Odoo refuses the superuser**: `Using the database user 'postgres' is a
   security risk, aborting.` Fixed with a dedicated `pbms_user` role (D24).

Result:

| Check | Result |
|---|---|
| Odoo `/web/login` | **HTTP 200** |
| Staff API `/docs` | **HTTP 200**, "Application startup complete" |
| Celery worker | **`celery@… ready`**, connected to redis, tasks registered |
| Modules in `pbms` DB | 23 installed, incl. `g2p_pbms`, `g2p_registry_type_addon`, `g2p_registry_addon` |
| Core models present | `g2p.program.definition`, `g2p.beneficiary.list`, `g2p.disbursement.cycle`, `g2p.entitlement.rule.definition` |
| **Our register in Odoo** | **`g2p.register.refugee_households` registered**, view XML loaded |
| Adapters | `REGISTERS = ['disability', 'farmer', 'household', 'refugee_household']` |
| Bridge | `http://bridge-disabled.invalid` — **0 error lines in the worker log** |

**Answer to the brief's question: PBMS does NOT need G2P Bridge to come up.**
Odoo, the staff API and the Celery worker all start and stay healthy with Bridge
absent and unreachable. No fallback to registers in `rpcms-registry` is needed.

**Honest limit of this test:** this proves the stack runs, the modules install
and the models exist. It does **not** yet prove a program → cycle →
beneficiary-list run end to end, which needs Keycloak auth plus a registry for
the adapters to read. That is Phase 4 work.

### Step 7 — mocks: **ALL SIX RUNNING AND TESTED**

`dev/compose/docker-compose.mocks.yaml`, one image, six services, ports
18101–18106. Each behind an abstract interface in `connectors/base.py` with one
HTTP implementation serving both mock and real endpoints.

| Tested | Result |
|---|---|
| ProGres `UGA-00423318` | `YES` + `PGV4-AUTH-20261113-A3F4C7` + timestamp, nothing else |
| ProGres inactive / unknown ID | `NO`, with no reason leaked |
| ProGres unreachable | `UNAVAILABLE` — **never a silent YES** |
| URSB active / dissolved | pass / fail |
| NGO Bureau valid / expired | pass + expiry `2027-12-31` / fail |
| UGPass | **5 real ECDSA P-256 signatures verify**; tampered hash → `verified=False`, 0 matching signatures |
| AMP | record returned; expenditure → `AMP-SUB-…`, goes nowhere |
| NIMES | `NIMES-SUB-…`, goes nowhere |
| Fault `error` | HTTP 503 |
| Fault `slow` 2 s | responded after **2013 ms** |
| Fault `timeout` | client timed out as intended |
| Reset | back to `YES` |
| `pytest` (connectors vs live mocks) | **12 passed** (4 lockstep + 8 integration) |

### Current machine state

| | |
|---|---|
| Containers running | 17 (reference registry) + 6 (mocks) + 6 (PBMS) = **29** |
| RAM | ~12–13 GB in use of 30 GB |
| Disk | **17 GB free (89 %)** — down from 27 GB. See Q9 |
| `refs/` | all four clones clean, never edited |

**Status: STOP — Phase 2 complete. Awaiting the real `rpcms-workflow.md` and
approval to proceed.**

---

## 2026-11-13 — the real workflow document, and corrections C1 + C2

The user supplied `docs/RPCMS on OpenG2P Gen 2 Build Understanding and
Workflow.docx`. Extracted to `docs/rpcms-workflow.md`. It supersedes D11.
It confirmed the nine steps, the entities and all six design rules, and moved
three things. See "The real workflow document" in `docs/DECISIONS.md`.

### Verifying the doc's own §9 question

> "confirm that the features we rely on (field agent, notifications, ODK
> importer, cross-programme rules) exist in the target release"

| Feature | Verdict | How it was checked |
|---|---|---|
| Field agent | **ABSENT** | `grep -ril 'field.agent'` over `refs/pbms` and `refs/pbms-connectors` → 0 hits |
| Notifications | **PRESENT** | `openg2p_registry_core/helpers/notification.py`, imported by the registry Celery worker; PBMS has 3 `ir_cron` rows |
| ODK importer | **ABSENT** | The `odk` hits were base64 noise in `package-lock.json` and theme SQL; `grep -oE '\bodk\b'` → 0. **A real file-import pipeline does exist**: `g2p_registry_import_file_configuration`, `import_file_process_queue`/`_log`, `ingestion_configuration`, `ingestion_pipeline`, staff-UI import screens, partner-api ingestion endpoint |
| Cross-programme rules | **PARTLY — and now fully answered, see C1** | PBMS has `g2p.eligibility.rule.definition`, `.entitlement.`, `.priority.` |

### C2 — locations and assistance codes move to Master Data: **DONE**

The platform already integrates Master Data: `G2PGeo.geo_lowest_level_value_id`
triggers `G2PGeoHierarchyService`, which fills `geo_code_hierarchy_json` from
the Master Data API, and `G2PAttributeValueValidator` validates coded fields
against Master Data code lists.

* `AssistanceTypeEnum` **deleted**. `assistance_type` is now a plain `String`
  validated against the Master Data attribute `ASSISTANCE_TYPE`.
  `DEMO_ASSISTANCE_TYPES` remains only as the seed fixture.
* `settlement` / `zone` / `village` / `district` are now documented **derived**
  caches of the Master Data hierarchy; `geo_lowest_level_value_id` is the authority.
* `GeoDerivationService` flattens the hierarchy onto those columns.
* `dev/seed/master_data_seed.sql` seeds the demo geography and code lists.

A load-bearing detail found by reading the platform source: `MasterDataClient`
keys its code dict by **`attribute_id`**, and `G2PAttributeValueValidator` looks
up `codes[field.upper()]`. So for `assistance_type` to validate with no explicit
field map, the `attribute_id` must literally be the string `ASSISTANCE_TYPE` —
not a UUID. The seed sets it accordingly.

| Check | Result |
|---|---|
| Seed applied to `master_data` DB | geo_levels=4, geo_values=13, attributes=2, attribute_values=12 |
| Hierarchy resolves | `geo-swinga` → village=swinga, zone=zone_3, settlement=bidibidi, district=yumbe |
| `ASSISTANCE_TYPE` list | 7 codes, `CASH_FOR_FOOD` first |

First seed attempt failed: `ON CONFLICT (value_id)` — `g2p_attribute_values`
has a **composite** PK `(value_id, attribute_id)`. Fixed and re-applied.

### C1 — the duplicate rule moves to PBMS: **DONE**

**The key finding.** PBMS eligibility rules are Odoo-style `pbms_domain`
strings compiled by `domain.sqlalchemy_clause(domain, model, allowed)` against
**one model**. The duplicate question spans the household register and the
assistance ledger, so **a plain eligibility domain cannot express it.** That
settles the "cross-programme rules" item above, and it is exactly why the
document lists step 5's build type as *Custom (cross-partner rule, referral)*.

The split as built:

| Side | Owns |
|---|---|
| **Registry** (`rpcms-registry`) | the ledger table, its `UNIQUE (household_progres_id, assistance_type, cycle_code)` constraint — which cannot live anywhere else — and a read-only pre-check/lookup service |
| **PBMS** (`rpcms-pbms`) | **the decision.** `CrossPartnerDuplicateRule` + a read model of the ledger, hooked into `RefugeeHouseholdDB.iter_eligible_ids`, producing the referral message |

Deliberate behaviours:

* **Unconfigured = switched off.** Without both an assistance type and a cycle
  the rule excludes nobody. It does not guess: silently excluding or silently
  passing everyone would both be worse.
* **Unsynced rows never block**, but they set `is_provisional` and are counted
  and logged, so a clean pass is not mistaken for proof (Q8).
* The assistance type and cycle come from configuration today and are marked
  **PHASE 4 WIRING POINT** — they belong to the programme and disbursement cycle.

### Tests after C1 + C2

| Suite | Before | After |
|---|---|---|
| `rpcms-registry` | 12 | **31 passed** |
| `rpcms-pbms` | 29 | **37 passed** |

`openg2p-fastapi-common` and the `openg2p-registry-core` package from the
reference clone are now installed in `dev/.venv` (non-editable; `refs/` verified
still clean), which made real ORM tests possible for the first time. New
structural tests assert, against the actual SQLAlchemy metadata: the ledger
carries the duplicate `UNIQUE` constraint; history and intake-form tables do
**not**; every key column is `NOT NULL` (a NULL would let Postgres treat rows as
distinct and silently defeat the rule); `RefugeeHousehold` holds no ProGres
profile columns; the ledger holds no payment columns; and there is no
`HouseholdMember` model.

### Operational

The machine rebooted at ~14:01; both stacks were down because only the mocks
had a restart policy. PBMS services now carry `restart: unless-stopped` and
`dev/up.sh [all|mocks|pbms|registry]` brings everything back. PBMS recovered in
10 s with volumes intact; the gate stack was restarted and is healthy again.

---

## 2026-11-13 — Phase 3 steps 1–2 (analysis only, nothing deleted)

### Step 1 — Gen 1 reuse check

Read `addons/rpcms_core` (13 models) and the MOWSA modules. Output:
`docs/gen1-reuse-notes.md`. **No Gen 1 code copied** — Gen 1 is Odoo, Gen 2 is
FastAPI + SQLAlchemy, so nothing would transfer regardless of the rule.

**Six ideas found that are gaps in the Gen 2 build already written:**

| | Idea | Why it matters |
|---|---|---|
| 1.1 | `client_event_uuid` with its own `UNIQUE`, separate from the duplicate key | A retried offline sync would otherwise be rejected as a *duplicate assistance case*. Needed before the offline web form, or the first flaky sync in the demo produces a false duplicate |
| 1.2 | `detection` = `precheck` \| **`race`** on the duplicate case | When the DB constraint fires under concurrency a referral must still be recorded. Our code currently has nowhere to put that |
| 1.3 | A referral **record** (attempted/conflicting party, state open→reviewed→dismissed), not an advisory string | The document asks for a referral workflow; a sentence cannot be reviewed or closed. Covers C4 |
| 1.4 | `adapter_mode` persisted on each row | We return `is_mock` but never store it. In a system selling traceability, the audit row must say whether ProGres or a MOCK answered |
| 1.5 + 1.6 | Authentication as a record with a computed `consumed` flag | One ProGres auth, one handover. Our free-text `progres_auth_reference` could be pasted onto ten records unchallenged. `credential_supplied` is a neat privacy pattern: proves a biometric was presented without retaining it |
| 1.7 | Partner-level row ownership | The ledger is **shared between competing partners**. The duplicate check must answer "has anyone served this household?" without disclosing who/what/how much to a rival. We have no access-control story — **Q16** |

Two more for later: Gen 1 **has a full ODK importer**
(`Gen-1 Modules/openg2p-registry-develop/g2p_odk_importer`) that Gen 2 lacks —
which is where the document's "can be brought in with the ODK importer"
assumption comes from; and MOWSA's `g2p.woreda.filter` models partner-to-area as
queryable rows, which is what the service-point overlap check needs.

Gen 1 independently arrived at the **same duplicate key** and the same
no-payments rule — useful corroboration.

### Step 2 — KEEP / REMOVE table

Output: `docs/gen1-keep-remove.md`. 11 REMOVE items (~834 MB + 4 databases),
13 KEEP items.

**Catch worth recording:** `~/odoo-dev/python311` looks like Gen 1 leftovers but
is **the interpreter `dev/.venv` was built on** (`pyvenv.cfg` →
`python311/bin/python3.11`). Removing it would break every Gen 2 test. It is on
the KEEP list with a warning.

Pre-approval verification:

| Check | Result |
|---|---|
| Backup integrity | **17/17 checksums OK** |
| Working tree vs backup | `git status` output diffed against the copy recorded at backup time — **no difference** |
| Gen 1 commits pushed | 0 ahead / 0 behind `origin/master` |
| Gen 2 references to Gen 1 paths | **none** (grep over `*.py`, `*.yaml`, `*.yml`, `*.sh`, `*.toml`, Dockerfiles) |
| `odoo-dev/config/odoo.conf` | no RPCMS reference — generic Odoo |
| `odoo-dev/odoo` working tree | clean, 0 uncommitted |
| Gen 1 containers / images / volumes / units / crons / processes | **none exist** |

**Status: STOP — nothing deleted. Awaiting explicit approval of the REMOVE list.**

---

## 2026-11-13 — Phase 3 step 3: Gen 1 REMOVED (approved)

User approved the full REMOVE list, plus folding in Gen 1 ideas 1.1
(`client_event_uuid`) and 1.2 + 1.3 (referral record with `detection`).

### Safety checks run immediately before deleting

A checksum pass is not proof a backup is usable, so a **real restore test** was
done first, into a scratch directory, and then thrown away:

| Test | Result |
|---|---|
| `sha256sum -c MANIFEST.sha256` | 17/17 OK |
| `git bundle verify` | "The bundle records a complete history", exit 0, 4 refs at `d357973` |
| **Clone from the bundle** | **3,749 tracked files** restored |
| **Overlay the worktree tarball** | 10 `rpcms_core` models; `rpcms_assistance_event.py` present with **12 `client_event_uuid` references** |
| **`pg_restore` of `pbms_demo.dump`** into a scratch DB | **206 tables, 16 `rpcms.*` models**; scratch DB then dropped |
| `pgrep odoo-bin` | none |
| Open connections to the 4 databases | 0 |

An earlier `grep -c 'complete history'` returned 0 and looked alarming; it was
an artefact of running `git bundle verify` from inside a non-git directory. The
raw command returns exit 0. Checked before, not after, deleting.

### Removed

| Item | Size |
|---|---|
| `~/openG2P/RPCMS_Gen1` | 179 MB |
| `~/odoo-dev/rpcms-venv` | 317 MB |
| `~/odoo-dev/rpcms-venv311` | 323 MB |
| `~/odoo-dev/rpcms-addons` | 24 KB |
| `~/odoo-dev/run/pbms` | 7.5 MB |
| `~/odoo-dev/run/social-registry` | 9.0 MB |
| DBs `social_registry_demo`, `pbms_demo`, `rpcms_m1_test`, `rpcms_registry_test` | 125 MB |

### Verified after

| Check | Result |
|---|---|
| Gen 1 paths | all **gone** |
| Gen 1 databases | **0 remain** (`odoo17_dev` and `postgres` only) |
| KEEP list | all 8 items **present** |
| Backup | **17/17 OK**, untouched |
| `dev/.venv` (the `python311` risk) | **Python 3.11.18, works** |
| `rpcms-registry` tests | **31 passed** |
| `rpcms-pbms` tests | **37 passed** |
| Stacks | 17 + 6 + 6 containers; Odoo 200, registry staff-api 200 |
| Disk | 18 GB → **19 GB free** |
| `~/openG2P/` | now contains only `.git` and `RPCM` |

### Inventory gap found by the post-removal sweep — NOT deleted

`~/Downloads/OneDrive_1_11-5-2026/` holds **36 MB** of MOWSA source archives:
`openg2p-mowsa-17.0-develop.zip`, `openg2p-mowsa-pbms-17.0-develop.zip`,
`openg2p-mowsa-tools-develop.zip`. These are the originals the Gen 1 modules
were extracted from.

They were **missing from `gen1-inventory.md`**: the Phase 0 search matched
`*rpcms*` and `*workflow*`, and these are named `*mowsa*`. They were therefore
never on the approved REMOVE list, so **they have been left in place**. Flagged
to the user rather than removed on my own initiative.

### Gen 1 ideas folded in (approved)

**1.1 — `client_event_uuid`.** Added to the ledger with its **own** UNIQUE
constraint, deliberately separate from the duplicate key, plus `capture_mode`
(ONLINE/OFFLINE, distinct from `sync_status`). The ledger now carries two
constraints answering two different questions:

| Constraint | Question |
|---|---|
| `uq_rpcms_assistance_household_type_cycle` | is this household being served twice? |
| `uq_rpcms_assistance_client_event_uuid` | is this the same handover arriving twice? |

`AssistanceReferralService.is_retry_not_duplicate(constraint_name)` tells them
apart at the `IntegrityError` handler. Both violations look identical to the
application; treating a retry as double-dipping would accuse a partner of fraud
for a flaky network.

**1.2 + 1.3 — the referral record.** New register `AssistanceReferral`
(`g2p_register_assistance_referrals`), a child TABLE of the ledger: what was
attempted, what it collided with, `detection` (`PRECHECK` | `RACE`),
`detected_at`, `value_ugx_avoided` (the demo's "UGX 150,000 avoided" figure),
a review state `OPEN → REVIEWED | DISMISSED`, and `adapter_mode`.
`AssistanceReferralService.from_precheck()` and `.from_race()` build it from
either path — the RACE path being the one that is easy to lose, since a
constraint violation deep in a transaction is tempting to return as an error
and forget.

Note on `conflicting_partner_id`: it is **stored** but disclosing it to the
blocked partner is a policy question (Q16). Storing is not showing.

New enums: `DetectionEnum`, `ReferralStateEnum`, `CaptureModeEnum`,
`AdapterModeEnum`. Seed SQL now declares **6 registers**.

| Check | Result |
|---|---|
| `rpcms-registry` tests | 31 → **45 passed** |
| `rpcms-pbms` tests | **37 passed** |
| `helm lint` / `helm template` | 0 failed / **39 resources** |
| Seed SQL | parses against Postgres |

Not taken this round (available in `gen1-reuse-notes.md` when wanted): 1.4
persisted `adapter_mode` on every connector-written row (the enum and the
referral column exist; the other registers do not use it yet), 1.5/1.6
authentication as a consumable record, 1.7/Q16 partner visibility rules, 1.8
ODK ingestion, 1.9 partner-area as queryable rows.

---

## 2026-11-13 — all stacks stopped at the user's request; run guide written

User asked to shut everything down and be told how to start it themselves.

**Stopped** (`docker compose stop`, not `down`, so all data survives): mocks,
PBMS and the reference gate stack — 29 containers. Verified: 0 of ours running,
all 19 ports free, named volumes `rpcms-pbms_pbms_pgdata` and
`rpcms-pbms_pbms_odoo_data` intact. The `postgres:17.6` container still running
is **OpenCRVS**, not ours, and was left alone.

One action was correctly refused mid-task: briefly starting the gate postgres to
check whether the Master Data seed survived. The user had said not to start
anything, so the same fact was established with read-only `docker inspect`
instead.

**Storage finding that matters for restarts:**

| Stack | Volume | Survives `down -v`? |
|---|---|---|
| PBMS | **named** (`rpcms-pbms_pbms_pgdata`, `..._odoo_data`) | yes |
| Reference registry | **anonymous** | **no** |

`run-compose-gate.sh` runs `docker compose down -v` on every invocation, so
starting the registry stack **destroys the Master Data seed** (geo hierarchy and
the `ASSISTANCE_TYPE` / `SECTOR` code lists). `dev/up.sh` now re-seeds
automatically after `registry`, and gained a `seed` target to redo it by hand.

`dev/up.sh` rewritten with: `all | mocks | pbms | registry | seed | status | stop`.

**Credentials located** for the guide: registry staff UI `func-ft-e2e` /
`func-ft-e2e-pass` (Keycloak realm `staff`); Keycloak admin `admin`/`admin`;
AWE approvers `alex.carter` / `alex.carter-pass` and `nina.patel` /
`nina.patel-pass`; Odoo `admin`/`admin`.

**Written:** `docs/RUNNING.md` — start commands, the full port map, what is
genuinely visible today, what survives what, and the known start-up pitfalls.

**Stated plainly in that guide:** the RPCMS registry extension is written,
tested (45 tests) and its chart renders, but its Docker images have **never been
built or run**. The UI on :3000 is the platform's *reference* registry, not
RPCMS. Building and deploying those images is the first Phase 4 task.

---

## 2026-11-13 — registry UI unreachable in a browser: diagnosed and fixed

User reported `localhost:3000` unreachable after starting the stacks themselves.

**Not a local misconfiguration.** The page serves fine — `/` → 307 → `/en` →
200, title "Registry", then "Loading…". The failure is at **login**: the IAM
`login_providers` row issues

```
authorization_endpoint = http://keycloak:8080/realms/staff/protocol/openid-connect/auth
```

`keycloak:8080` is Docker-internal. Containers resolve it; a host browser cannot.
Upstream knows — `functional-testing/ui/helpers/auth.ts` says so verbatim
("IAM issues http://keycloak:8080 URLs; the host browser can only reach
localhost:18080") and their Playwright tests install a route interceptor that
rewrites the origin. The gate stack was built for CI, never for a human browser.

Rejected: repointing the endpoints at `localhost:18080`. `KC_HOSTNAME_URL` is
`http://keycloak:8080`, so changing only the browser-facing URL would break the
issuer match, and `localhost:18080` is unreachable from inside the containers
that do the token exchange.

**Fix applied** — make the hostname mean the same thing on both sides, so the
issuer stays consistent:

1. Keycloak now also published on host port **8080** (8080 was free; verified).
   The mapping is in `dev/ref-stack/.../docker-compose.gate.yaml`, our
   **disposable** copy — `refs/` remains pristine. Original saved as
   `docker-compose.gate.yaml.bak-before-8080`.
2. User adds one `/etc/hosts` line (needs sudo, so theirs to run):
   `127.0.0.1 keycloak`.

Verified with `curl --resolve keycloak:8080:127.0.0.1`, which is exactly what
the browser will do once the hosts entry exists:

| Check | Result |
|---|---|
| `http://keycloak:8080/realms/staff/.well-known/openid-configuration` | **200** |
| The real `authorization_endpoint` with client_id + redirect_uri | **200** (login form) |
| Keycloak on `:8080` / `:18080` | 200 / 200 — same instance |

`dev/up.sh status` now warns while the hosts entry is missing and prints the
idempotent command. Documented in `docs/RUNNING.md` §2.1.

**After the change:** 29 containers running, Registry UI 200, registry staff API
200, PBMS Odoo 200, PBMS staff API 200, both Keycloak ports 200, mock 200,
Master Data seed intact (13 geo values, 7 assistance codes).

---

## 2026-11-13 — user confusion about what is visible; a real defect found

User asked why "our registry looks like the farmer registry", where the NGO
partner and refugee registration screens are, and what PBMS is for.

### Why :3000 looks like a farmer registry — because it is one

Evidence from the running stack:

```
REGISTRY_EXTENSION_MODULE = openg2p_registry_reference_extension
registers: Individual, Household, IndividualLand, IndividualLivestock,
           IndividualLivelihood, HouseholdAsset, ...
RPCMS tables in that database: NONE
```

The registry on :3000 is the **platform's own reference extension**, shipped in
the base image. `rpcms-registry` is written and tested (45 tests, chart renders
39 resources) but its Docker images have **never been built or run**, so none
of RefugeeHousehold, NGOPartner, AssistanceLedger, SelfRelianceSurvey,
IdRenewalRequest or AssistanceReferral exists in any running system.

### Defect found and fixed: the PBMS register had no menu item

`g2p.register.refugee_households` was installed, with a working action and
views — but `views/menu.xml` was never updated, so **nothing in the UI linked
to it**. Upstream's three registers each have a `<menuitem>`; mine did not.
That is why the user could not find it. My own omission from Phase 2 step 5.

Fixed: added `menu_g2p_register_refugee_household` under
`g2p_pbms.menu_g2p_registry`, rebuilt `rpcms-pbms-odoo:local` (the addon is
COPYed at image build time, so editing the source alone changed nothing in the
container), restarted and ran `-u g2p_registry_addon`.

Now visible at **PBMS → Registry Models → Refugee Households (RPCMS)**.

Note: `Model g2p.register.refugee_households has no table` in the Odoo log is
expected and applies equally to upstream's three registers — all are
`_auto = False`, read through the registry adapters rather than Odoo tables.

### What the user mistook for "Teams/Discord"

Odoo's stock **Discuss** app, pulled in by the `mail` dependency, alongside
Documents, Website, Link Tracker. Not PBMS. The real menu is **PBMS** →
Approvals, Programs, Enrolment Cycles, Disbursement Cycles, Master Data,
Registry Models.

---

## 2026-11-13 — Phase 4 step 0: **the RPCMS registry is deployed**

The gap the user kept running into is closed: `:3000` no longer serves the
platform's reference registry. It serves RPCMS.

### Build failure, and its cause

All three image builds failed at `pip install /app/rpcms-extension` with
`metadata-generation-failed`. The real error was buried: hatchling raised
`OSError: Readme file does not exist: README.md`. `pyproject.toml` declares
`readme = "README.md"`, but the README written in Phase 2 went to the **repo
root**, not inside `rpcms-extension/`. farmer-extension has one in its package
directory. Added `rpcms-extension/README.md`; all three built.

Worth noting: the first run used `docker build -q`, which hid the hatchling
traceback entirely and showed only the failing RUN line.

### How the switch works

`staff-ui` is configured with `BACKEND_API_URL=http://staff-api:8000`. Rather
than reconfigure the UI, the RPCMS containers take the **network aliases**
`staff-api` and `partner-api` on the gate network, so the UI reaches RPCMS with
no change to its own config. The reference services must be stopped first, or
the alias round-robins between two different registries.

| | |
|---|---|
| Images | `rpcms-registry-{staff-api,partner-api,celery}:local`, `FROM openg2p/openg2p-registry-*:1.2.2-rc.700` |
| Extension | `REGISTRY_EXTENSION_MODULE=openg2p_registry_rpcms_extension` |
| Database | **`rpcms_registry`**, separate from the reference `registry`, with `pg_trgm` |
| New compose | `dev/compose/docker-compose.rpcms-registry.yaml` |
| Repeatable via | `dev/up.sh rpcms-registry` (also run by `dev/up.sh`) |

The staff-api image's CMD runs `python3 -m openg2p_registry_staff_api.main
migrate` before gunicorn, so our `Initializer.migrate_database` created the
tables on first start.

Also set `MASTER_DATA_API_URL` on all three services — the gate configures only
the Master Data **database**, but C2's geo hierarchy and `ASSISTANCE_TYPE`
validation go through `MasterDataClient`, which needs the API. Its token URL
falls back to the partner-management admin credentials, which are present.

### Verified live

| Check | Result |
|---|---|
| Tables created in `rpcms_registry` | **18 RPCMS tables** (6 registers × register/history/intake-form), 77 total |
| Both constraints present | `uq_rpcms_assistance_household_type_cycle` **and** `uq_rpcms_assistance_client_event_uuid` |
| Register definitions seeded | 6 registers |
| `staff-ui` resolves `staff-api` | → `172.19.0.15` = `rpcms-registry-staff-api` |
| Extension actually serving | `openg2p_registry_rpcms_extension` |
| UI / staff API / partner API | 200 / 200 / 200 |
| Tests | 45 + 37 passed |

### The duplicate rule proven against the real database

| Step | Result |
|---|---|
| 1. Nile Hope records cash-for-food, Mary Poni, 2026-03 | inserted |
| 2. West Nile Relief Partners, **same** household + type + cycle | **rejected** — `uq_rpcms_assistance_household_type_cycle` |
| 3. Same household, cycle **2026-04** | inserted — a different cycle is not a duplicate |
| 4. Retried offline sync, **same `client_event_uuid`** | **rejected** — `uq_rpcms_assistance_client_event_uuid` |

Cases 2 and 4 fail on **different constraints**, which is exactly what
`AssistanceReferralService.is_retry_not_duplicate()` keys on: case 2 is
double-dipping and must raise a referral; case 4 is a flaky network and must
not. Proof rows deleted afterwards; ledger back to 0 rows.

---

## 2026-11-13 — `dev/up.sh` failed on a stale Docker network; fixed

User ran the full `dev/up.sh`. The gate stack came up and passed, Master Data
seeded, then the RPCMS registry step died:

```
Error response from daemon: failed to set up container networking:
network 591a3f33...cd34c not found
```

**Cause.** `run-compose-gate.sh` runs `docker compose down -v --remove-orphans`
on every start, which destroys and recreates `func-gate-rp_default`. Our
registry compose joins that network as `external: true`, and the containers from
the previous session stored the **old** network ID. Starting an existing
container with a vanished network ID fails with exit 128.

Confirmed by inspection: containers held `591a3f33…`, the live network was
`b669c0c7…`.

**Fix.** `up_rpcms_registry()` now runs `docker compose … down --remove-orphans`
before `up -d`, so the containers are recreated against whatever network exists
at that moment. Starting them was never enough; they had to be rebuilt.

**Second consequence of the same `down -v`:** it destroys the gate's Postgres
volume, so the `rpcms_registry` database goes with it. The existing steps
already handle this — `up_rpcms_registry()` recreates the database with
`pg_trgm`, the staff-api image's CMD runs `migrate` on boot, and the register
metadata is re-seeded afterwards. Verified end to end after recovery:

| Check | Result |
|---|---|
| Tables in `rpcms_registry` | 77 total, **18 RPCMS** |
| Both unique constraints | present |
| Registers seeded | all 6 |
| `staff-ui` → `staff-api` | `172.19.0.16` = `rpcms-registry-staff-api` |
| UI / staff API / partner API | 200 / 200 / 200 |

So a full `dev/up.sh` is now idempotent: gate wipe → database recreate →
migrate → seed, with no manual steps.

---

## 2026-11-13 — "there is nothing to click": the missing register UI metadata

User logged in, saw the three registers in the dropdown, and asked how to
actually register anything. They were right to be confused — **there was
genuinely nothing to click.**

### The gap

A register needs more than a definition and a table. The platform builds its
screens from several metadata tables, and only one of them was populated:

| Table | Was | Controls |
|---|---|---|
| `g2p_register_definitions` | **6** | which registers exist — why they appeared in the dropdown |
| `g2p_register_sections` | **0** | field groups + the widget layout |
| `g2p_register_schemas` | **0** | search-result columns and filters |
| `g2p_register_ui_tabs` / `_tab_sections` | **0** | how a saved record is laid out |
| `g2p_intake_form_definitions` | **0** | **the form you type into** |
| `g2p_intake_form_ui_tabs` / `_tab_sections` | **0** | that form's layout |

farmer-registry carries 976 lines across 11 such files; we had 77 in one.

### Built

`dev/seed/generate_register_metadata.py` generates seven SQL files from a
field list, so the JSON blobs are not hand-written. Covers the two registers
the demo starts with:

* **NGOPartner** — 4 sections: Organisation, Registration & Permit, Operating
  Areas, Memorandum of Understanding.
* **RefugeeHousehold** — 3 sections: Identity, Household Composition, Location.

Useful discoveries from the farmer template: valid widget types are
`text/select/number/date/boolean/radio/table/file/parent-lookup`, plus
**`geo-hierarchy`** (Master Data) and **`id-authentication`** — the latter two
matter for C2 and for the ProGres step. A widget pulls options from Master Data
with `{"type":"api","service":"attributes","endpoint":"values",
"params":{"attribute_id":"SECTOR"}}`, which is how the Sector field reads the
code list rather than a hard-coded enum.

### Verified

| Check | Result |
|---|---|
| All 8 metadata files applied | no errors; conflict targets checked against real PKs first |
| Rows | sections 7, schemas 2, register tabs 2 + 7, intake forms 2, form tabs 2 + 7 |
| **Widget → column mapping** | **26 widgets checked, 26 valid, 0 broken** |
| staff-api / UI after restart | 200 / 200 |

### Still without forms (deliberate, next)

AssistanceLedger, AssistanceReferral, SelfRelianceSurvey, IdRenewalRequest —
these are written by the workflow rather than typed in by hand, so they need
forms only where the demo requires manual entry.

### Navigation confusions cleared up

* `localhost:18069` serves Odoo's **Website** app ("Your Logo"). The backend is
  **`localhost:18069/web`** — `/odoo` 404s on this version.
* **Discuss** is Odoo's stock chat, pulled in by the `mail` dependency. Not PBMS.

---

## 2026-11-16 — registry-only focus: a guided RPCMS UI

User: the platform UI is too complicated; show the actual flow; PBMS later.
Also asked whether "partner assigned to a programme" was the plan.

**Correction given.** The programme belongs to **PBMS** per their own workflow
document ("Programs and monthly cycles, project budget, entitlements"). For the
registry-only phase the **MoU** is what clears a partner to operate — which is
faithful to the document and needs no PBMS. User chose that.

**Decision.** The platform staff UI is generic registry administration (change
requests, approvals, exports, verifiable credentials) and cannot be simplified
without forking a Next.js app in `refs/`. Instead: a purpose-made guided UI
**alongside** it, so the platform UI still demonstrates that a real OpenG2P
registry is doing the work. User chose this over replacing :3000.

### Built: `rpcms-demo/` on :18200

A FastAPI service + one HTML page walking six steps: register a partner ->
verify (URSB + NGO Bureau) -> MoU (prepare + sign) -> register a household ->
authenticate (ProGres v4) -> record assistance with the duplicate check.

Built **FROM `rpcms-registry-staff-api:local`**, so the extension's own models,
connectors and services are already installed. The demo writes through the SAME
SQLAlchemy models the registry serves — so records created on :18200 appear on
:3000, and the duplicate rule it hits is the real PostgreSQL constraint, not a
reimplementation.

The mocks live in a separate compose project on their own network, so the demo
reaches them through `host.docker.internal` on their published ports rather
than forcing them onto the gate network. `dev/up.sh mocks` still works alone.

### Bug found and fixed during testing

`asyncpg.DataError: can't subtract offset-naive and offset-aware datetimes`.
The platform's columns are `TIMESTAMP WITHOUT TIME ZONE`, but the connectors,
the mocks and `AssistanceReferralService` all return **tz-aware** UTC. Added
`naive()` / `utcnow()` helpers and a `_naive_referral()` wrapper, applied at
every point a datetime crosses into the database.

Also seen once at startup: `relation "g2p_register_assistance_referrals" does
not exist` — the demo queried before the registry staff-api finished migrating.
Transient, not a defect.

### Verified end to end against the running stack

| Step | Result |
|---|---|
| Seed | 3 partners, 3 households, 1 prior handover by another partner |
| Verify Nile Hope | URSB **PASS**, NGO Bureau **PASS** → `COMPLIANT` |
| Verify Yumbe Livelihoods Trust | URSB **FAIL** (DISSOLVED), NGO Bureau **FAIL** (EXPIRED) → `NON_COMPLIANT` |
| MoU prepare → sign | `AWAITING_SIGNATURES` → `SIGNED`, 3 UGPass signatures, **QR verified true** |
| Authenticate UGA-00423318 | **YES** + reference; returns 3 fields, never returns 9 |
| Authenticate UGA-00402277 | **NO** (record inactive) |
| Mary Poni, cash-for-food, 2026-03 | **recorded** `DST-0187-00002` |
| UGA-00419907, same type + cycle | **BLOCKED**, `PRECHECK`, referral `OPEN`, UGX 150,000 avoided |
| Same household, cycle 2026-04 | **recorded** — a different cycle is not a duplicate |
| UI page | HTTP 200, 20.6 KB |
| Cross-check in the registry DB | ledger 3, partners 3, households 4, referrals 1 |

`dev/up.sh` gained a `demo` target and runs it as part of the full bring-up.
All services stopped afterwards.

## 2026-11-16 — PBMS mock, zone distribution, partner verification evidence

Built the PBMS side as a mock (`mocks/refugee_mocks/pbms.py`) so the programme
-> partner -> household money path can be demonstrated without a real PBMS.

Seeded programme `PRG-RHC-2026` "Refugee Health Camp", UGX 1,000,000,000.

| Step | Result |
|---|---|
| Partner NON_COMPLIANT | refused, before PBMS was told anything |
| Partner COMPLIANT, MoU DRAFT | refused, named the missing MoU |
| Partner COMPLIANT + MoU SIGNED | planned 3 zones, 10 households |
| First distribute | 10 handovers, 1,500,000 UGX recorded |
| Second distribute (same cycle) | 10 blocked as duplicates, 1,500,000 UGX avoided, 10 referrals |
| PBMS after | allocated 1,500,000, remaining 998,500,000 |

`plan()` is gated as well as `distribute()`: showing a split for a partner that
cannot legally operate invites someone to act on it.

Partner verification was reported as "not working". It was running — URSB
`URSB-20261116-F49328` and NGO Bureau `NGOB-20261116-DBC4FC` both returned
false and the record was saved NON_COMPLIANT. The defect was that none of that
evidence appeared on the form. Added `ursb_verified`, `ursb_check_reference`,
`ngo_bureau_verified`, `ngo_bureau_check_reference` as read-only fields, plus
`contact_person`.

Suite: 80 passed, 6 skipped. All services stopped afterwards.

## 2026-11-17 — real PBMS, Refugee PBMS service, 9-step console, form fixes

Client brief: remove the mock PBMS, integrate the real one, a separate Refugee PBMS
service + connector, the 9-step flow in a UI, location master data, configurable
eligibility, cycles, NGO form bug fixes, demo data, a demo guide. Full detail in
`refugee-registry/docs/DEMO_GUIDE.md`.

* **Mock PBMS removed** (container, `mocks/refugee_mocks/pbms.py`, HTTP PBMS connector,
  `distribution.py`, `scripts/distribute.py`). Real PBMS 4.0.0-rc.22 now runs from
  `refugee-registry/docker-compose.pbms.yaml` (images from `rpcms-pbms`, reusing the
  `rpcms-pbms_*` volumes), its `refugee_household` adapter pointed at `refugee_registry`.
* **Refugee PBMS service** (`refugee-pbms/`, :18200 — takes the port the old
  `rpcms-demo` used; do not run both) + **connector** (Odoo JSON-RPC, PBMS staff API,
  read-only `pbms_bgtask` for entitlement amounts). Own DB `refugee_pbms`.
* **Upstream PBMS bug** found by the E2E test and fixed in `rpcms-pbms` only:
  `_combine_db` failed for 3+ eligibility rules (`CompoundSelect` has no `.intersect`).
  `refs/pbms-connectors` still has it. Worth reporting upstream.
* **NGO form bug root cause:** `"section-editable": true` makes the platform force every
  widget editable. Now false everywhere; MoU status read-only, MoU fields disabled once
  SIGNED; server strips client values for server-owned fields. Also fixed: tab labels
  must be snake_case keys (`SYS-ERR-001` on Edit otherwise).
* **HouseholdMember register added** at the client's request — reverses D18. Fictional
  data only until consent is settled.
* Master Data: Region › District › Settlement › Zone, codes like `UG-WN-YUM-BDB-Z3`.
* Verified: 121 registry tests, 41 PBMS-fork tests, 62-check API E2E against real PBMS,
  18-check browser drive of the console, and the :3000 forms checked in headless Chrome.
  All test data removed afterwards. PBMS stack and console stopped after testing.

## 2026-11-18 — real build: console retired, PBMS addon + registry domain services

User: "implement it as a real build only, retire this console". Each step now runs
in the OpenG2P system that owns it, on its own screens. Detail in
`refugee-registry/docs/DEMO_GUIDE.md`.

* **PBMS addon `g2p_refugee_programme`** (in `rpcms-pbms/odoo`, installed/upgraded
  by `./run.sh pbms`): programme dates / benefit / amount / target locations, rule
  builder compiled to PBMS rules (scope + INTERSECT), partner-link gate (registry must
  say VALIDATED + SIGNED + compliant, on every create path), Link partner wizard,
  Run / Refresh / Approve eligibility, per-household results with reasons, cycles
  Draft→Active→Closed, entitlements view; refugee disbursement lists cannot be
  approved. Publishes RPCMS_PROGRAMME / RPCMS_PARTNER lists to Master Data.
* **Registry domain services** for all 7 registers. Found: approving ANY change
  request on :3000 failed ("No domain service found") — none existed. Step 3 =
  intake approval (post_ingest: VALIDATED, or REJECTED if checks failed); step 4 =
  "Sign MoU (demo)" checkbox via a change request (post_approve stamps it); step 6 =
  household form with programme / partner dropdowns, members list section, server
  checks against PBMS; composition calculated from members.
* **section-editable**: true breaks read-only in the UI, false makes the server refuse
  every edit; now OMITTED. Verified both in headless Chrome.
* Console data (incl. user-created PRG-2026-111) migrated into PBMS, then the console
  code, container, image and `refugee_pbms` DB were removed. Demo seed is now
  `scripts/demo_seed.py`. New mock partner Kiryandongo Community Aid (URSB
  80020007733105) for registering a passing partner live.
* Bug found in testing and fixed: the collector let an older PBMS list overwrite the
  latest results; now only the latest list of a programme / cycle is read.
* Note: the user's hand-entered partner/household/submissions were already gone at
  the start of the session (platform restarted 04:20, demo-seed re-created
  PRT-318742 at 04:22); DB stats show only my 5 test submissions were deleted.
* Verified: 129 registry tests, 41 PBMS-fork tests; PBMS E2E 37 checks; real-UI runs of
  steps 2, 3, 4, 6 on :3000 and programme creation in PBMS. Test data removed (3 closed
  AWE approval requests from the tests remain; deletion was blocked by the safety check).

## 2026-11-18 (later) — demo data files, a safe restart, and reset-demo

* **`mocks/data/ngo_partners.json`** created, mirroring progres_individuals.json:
  7 partners with URSB / permit numbers, what each check answers, the reference
  PRT-<last6>, the profile to type on the form, and a `_demo_seed` flag. It now
  drives BOTH compliance mocks AND scripts/demo_seed.py (read over the mock's new
  `/__mock__/known-partners`), so a partner is described in one place. Two new
  cases: Arua Women's Development Trust (URSB passes, permit expired — one failed
  check is enough) and two spare passing partners.
* progres_individuals.json: the comment now names the three ID groups
  (named cases / seeded / free spares) and each spare says so.
* **run.sh would have WIPED the database.** `platform_up` ran the platform's
  run-compose-gate.sh whenever postgres was not running, and that script starts
  with `docker compose down -v`. Since the user had stopped the stack, the next
  `./run.sh` would have destroyed the registry DB, Keycloak and Master Data. It
  now STARTS a stopped stack (71s, data intact, verified) and only creates one
  when the containers do not exist. Same for the PBMS stack.
* **`./run.sh reset-demo`** added (scripts/reset_demo.py): dry run by default,
  `--yes` to remove. Clears the RPCMS registers, submissions, change requests,
  AWE requests, every refugee programme in PBMS with its children, and the
  bg-task rows; keeps the forms, approval policies, Master Data and logins.
  The full destructive path was NOT executed (it would remove the user's
  PRG-2026-111); the dry run is verified and the operations are the ones used
  successfully in yesterday's cleanups.
* Bug caught in testing: the mock catalogue stripped keys starting with `_`, so
  `_demo_seed` never reached the seed and NO partners would have been created on
  a fresh machine. Fixed and verified by deleting a partner and re-seeding.
* 156 tests pass, including new ones that fail if the data files and the code
  disagree (reference format, stated outcome vs derived compliance, uniqueness,
  spare IDs) or if a register escapes reset-demo.

## 2026-11-18 (evening) — UI polish, validators, duplicate detection

Demo tomorrow. User asked for: readable field names, aligned forms, validators
(names must not contain digits), and duplicate detection on member names.

* **UI translations.** The staff UI renders `t.has(key) ? t(key) : key`, and the
  registry had NO row in `registry_languages`, so every RPCMS key showed raw
  (`functional_record_id`, `partner_details`, `NON_COMPLIANT`, `ngopartner`).
  Added 137 keys as `domain_translation`, generated with the forms.
* **Alignment, root cause.** The section grid gives each vertical panel an equal
  width share and lays a widget out as label | input, so a one-panel section
  puts inputs at ~50% while the geo widget (own 2-col grid) puts its own at 25%
  and 75% - Programme sat far right of Region. Every section is now 2 equal
  columns, or 1 column holding a full-width widget. Test enforces it.
  Household form split: Identity / Programme / Location / Members / Composition.
* **Validators** on both sides with matching patterns (a test compares them):
  person names letters-only, ProGres ID, URSB 14 digits, permit, email, age,
  money. Messages say what IS allowed.
* **Duplicate member detection** as asked: same name + age + sex in one
  household = the same row twice, refused naming both rows; same name with a
  different age is allowed, because two people really can share a name.
* **Duplicate identifiers** (ProGres ID, URSB no) now refused by name at the
  keystroke, distinguishing "already registered as X" from "on an unfinished
  form". Previously surfaced as SYS-ERR-001 several clicks later.
* **Regression found and fixed in testing:** splitting Programme and Location
  into separate sections meant neither payload carried both, so the
  target-area check silently stopped running. The intake hook now merges the
  saved row with the incoming one, and `validate_intake_submission` checks the
  whole household again before approval.
* PBMS: "Program Mnemonic" relabelled **Programme code** with an example
  (the user had typed a programme NAME into it), description -> Programme name.
* `./run.sh reset-demo --orphans` added: Tasks on :3000 is the AWE queue, so a
  submission deleted in the database leaves a task pointing at nothing. There
  are 10 such orphans from today's testing; the destructive run was BLOCKED by
  the safety classifier, so the user must run it.
* 166 tests pass. Verified in headless Chrome: labels, alignment, every
  validator, the duplicate member message, the out-of-area message, and a full
  household registration end to end. My test records were removed; the user's
  programme, partner and household are untouched.

## 2026-11-18 (late) — reset-demo bugs found by the user's first real run

The user ran `reset-demo --orphan --yes`. Two defects, both mine, both in the
delete path I had flagged as untested (the safety classifier blocked me from
exercising it, and I said the first real run would be theirs):

1. **A typo ran the WRONG COMMAND.** The flag is `--orphans`; `--orphan` did not
   match, so the script fell through to the FULL destructive reset. Arguments
   are now parsed strictly: an unknown option exits having changed nothing, and
   `--orphan`, `--orphaned`, `-y`, `--force` are accepted as aliases.
2. **ForeignKeyViolationError on approval_decision.** The AWE foreign keys form
   a CYCLE (approval_task.decision_id <-> approval_decision.task_id), so no
   delete order alone can work. The nullable side is now cleared first, then
   rows go child-before-parent: webhook_delivery, approval_event,
   approval_decision, approval_task, idempotency_key, approval_request.
   A third bug surfaced on the retry: the AWE keys are `character varying`,
   not uuid, so `any($1::uuid[])` failed - both sides are now cast to text.

Tests added that would have caught all three: the delete order is checked
against the real FK edges, and unknown/aliased flags are checked.

Then: 13 stale approval requests cleared (138 rows), AWE left with 0 requests
and its 8 policies intact; `demo-seed` reloaded (3 partners, 14 households,
PRG-2026-001 complete with 5 entitlements, PRG-2026-002 ready for eligibility).

Also, from the same screenshot: register list columns showed raw location CODES
(`UG-WN-ADJ-PAG-BA`). The columns hold codes on purpose, so the 30 codes are now
translated from seed/master_data.sql, a zone carrying its settlement:
"Pagirinya > Block A". 172 translation keys, 168 tests pass.

NOTE: the user's own programme ("Refugee Houshold Camp"), partner and household
were already gone before this session - an earlier full reset removed them.
The stack was already running when this session began and was left running.

---

## 2026-11-19 — handover document, then cleanup of the tree

**Written first:** `docs/HANDOVER.md` and a root `CLAUDE.md`, for a new Claude
account picking the project up cold. The handover covers what RPCMS is and the
eight client rules, where everything lives, how the nine steps map onto the two
products, how to run it, what is done / retired / deliberately not built, which
documents to trust (this one is chronological: **earlier entries describe
retired designs**), the gotchas that cost hours, and how the user works.

Two claims in the first draft were wrong and were corrected by checking:
`dev/ref-stack/registry-platform` is **required**, not superseded (it is what
`run.sh` boots the stack from), and `crop-registry/` was a separate upstream
clone kept as a worked example, not an abandoned RPCMS attempt.

**Then the cleanup**, at the user's request. Deleted, after confirming by grep
that the only reference from anything that runs was
`refugee-registry/run.sh:21 → ../dev/ref-stack/registry-platform`:

| Removed | |
|---|---|
| `crop-registry/` | separate upstream project, no longer needed |
| `rpcms-registry/`, `rpcms-demo/` | superseded by `refugee-registry/` and by the retired console |
| `dev/.venv` | 221 MB, rebuildable |
| `dev/up.sh`, `dev/README.md`, `dev/mocks/`, `dev/compose/`, `dev/seed/` | the old three-stack dev setup, superseded by `refugee-registry/run.sh` |
| `refs/farmer-registry/` | 122 MB reference clone, never read again |
| `docs/RUNNING.md` | stale: described `dev/up.sh` and the `:18200` console |
| build caches | `__pycache__`, `.pytest_cache`, `*.egg-info` |
| 10 dead `rpcms-*` containers, then all `rpcms-*` images | all exited two days ago; ~5.9 GB of images untagged |

**502M → 158M on disk.** `dev/` now holds only `ref-stack`; `refs/` holds only
`registry-platform`, `pbms`, `pbms-connectors`.

Verified after each stage: the platform checkout intact (`gate compose OK`,
`keycloak seed OK`), **168 tests pass / 6 skipped**, and the stack starts and
still has its data — 1 partner, 1 household, 4 members, `PRG-026-001` ACTIVE in
PBMS. (The user had reseeded a single partner/household of their own since the
last session; `demo-seed` was not re-run.)

### A trap the cleanup exposed, now in HANDOVER §7

The two volumes `rpcms-pbms_pbms_pgdata` and `rpcms-pbms_pbms_odoo_data` are
**live PBMS data** despite carrying the same `rpcms-` prefix as everything that
was just retired. Worse, `func-gate-rp-postgres-1` — registry, Master Data and
AWE — stores its data in an **anonymous** volume created by the platform's own
compose file, and bind-mounts `compose-init-db.sh` out of `dev/ref-stack`. So:
never `docker volume prune`, never `docker rm` the platform containers to
restart them, and never delete `dev/ref-stack`. Nothing here is in git.

`HANDOVER.md` §2 and §6 and `CLAUDE.md` were then rewritten to describe the
cleaned tree, because the cleanup had invalidated the documents written hours
earlier. Both now say explicitly that a reference to any deleted path predates
19 November.

---

## 2026-11-19 (later) — the programme amount, the entitlement rule, and what is left

The client's complaint: on the PBMS programme page, *start date, end date,
benefit type, **amount per household*** read as though the last one were the
programme's own amount. It is misleading, and it was the only amount there.

Split in two, each where it belongs:

| | Where it is now | Meaning |
|---|---|---|
| `rpcms_total_amount` — **Programme amount (UGX)** | programme page | the whole programme's budget |
| `rpcms_benefit_amount` — **Amount per household (UGX)** | **Cycles & entitlements** tab, in an *Entitlement rule* group | what one eligible household gets |

The per-household field was NOT renamed: it already meant exactly this (it is
what PBMS's entitlement rule quantity is set from), so moving and relabelling it
needed no migration and could not lose the live value. Only the new budget field
was added.

**Tracking, which is what the budget is for.** `rpcms_amount_assigned` sums the
entitlements still `assigned` across every cycle (a superseded one does not
count), `rpcms_amount_remaining` is the difference, and `rpcms_budget_note` says
it in words - *"UGX 750,000 of UGX 5,000,000 assigned, UGX 4,250,000 left -
enough for 28 more households at UGX 150,000 each."* Shown on the programme page
in a **Budget** block and again beside the entitlement rule.

Two guards, deliberately different in strength:

* **blocked** - an amount per household larger than the whole programme amount;
* **warned, never blocked** - an assignment that would take the programme over
  its amount. Whether OPM allows over-commitment is an open policy question the
  client is taking to their seniors, and RPCMS pays nothing either way, so it
  records the entitlements and names the figures.

`max_quantity` on the programme benefit code stays the per-household amount, as
the client asked ("as of now ... not the complete amount").

### Three things found by checking rather than assuming

1. **The addon edit never reached Odoo.** The addon is baked into
   `refugee-pbms-odoo:local`, and `run.sh` built the image but then ran
   `docker compose start`, which reuses the old *container*. The first
   verification showed every new field missing. `pbms_up` now compares each
   container's image id with the built one and recreates on a difference.
2. **A field shown twice in one Odoo form shares its modifiers.** The Budget
   block's `readonly="1"` silently froze the editable copy in the Cycles tab,
   though the compiled arch had no readonly on it. Fixed with a read-only mirror
   field, `rpcms_benefit_amount_shown`. (Related: a non-required Odoo input draws
   no box, so it reads as static text in a screenshot - the DOM said `input:true`.)
3. **The live programme's entitlement rule had drifted**: the form said UGX
   20,000 per household while PBMS's rule said 10,000, because PBMS's own
   *Entitlement Rules* tab edits the same record and nothing synced back. That
   tab is now hidden for refugee programmes (its *Eligibility Rules* tab already
   was), and **Assign entitlements** re-asserts the quantity before computing.
   The drifted rule was repaired to 20,000, matching what the screen showed.

**Verified** on the running stack over JSON-RPC and in a real browser: the new
fields exist, both views compile with inheritance applied, the amount reaches
`PRG-026-001-ENT` and `max_quantity` when changed, every branch of the budget
note, the over-commitment warning firing at 3 households and silent at 1, and
the form rendered in headless Chrome. Temporary test rows and every amount
written during testing were rolled back or restored.

**Demo data:** each seeded programme now carries a `total` - PRG-2026-001 UGX
5,000,000 against 150,000 per household, PRG-2026-002 UGX 9,000,000 against
300,000 - so a demo ends with a visible remaining balance. `demo_seed` backfills
the total on a programme seeded before the field existed.

Tests 168 -> **175 passed, 6 skipped**: the demo programme specs are now checked
for completeness, for per-household <= total (which the addon rejects on write,
halfway through a seed), and for a budget big enough to leave something over.

---

## 2026-11-19 (later still) — Base Registry trimmed to refugee households

The client: *"in base registry it is showing some defaults registry like farmer,
household and disability — remove that as well, not needed in this."* Correct —
RPCMS serves one register, and a programme pointed at any of the others would
have had no data behind it.

Removed from the fork, not merely hidden:

| File | What went |
|---|---|
| `odoo/g2p_registry_type_addon/models/registry_type.py` | `FARMER`, `HOUSEHOLD`, `DISABILITY` from the enum and from `MODEL_MAPPING` |
| `odoo/g2p_registry_addon/models/` | `farmer_registry.py`, `household.py`, `disability_registry.py` |
| `odoo/g2p_registry_addon/views/registry/` | the three matching view files |
| `odoo/g2p_registry_addon/views/{eligibility,entitlement,priority,bgtask}/` | deleted whole: every one injected a domain widget **per registry type** and covered only the three removed types - none ever had a refugee block |
| `views/menu.xml` | the Farmer / Register Household / Disability menu items |
| `security/ir.model.access.csv` | their six access rows |

Upstream `g2p_pbms` only ever calls `G2PRegistryType.selection()` and
`G2PTargetModelMapping.get_target_model_name()` - no member is referenced by
name - so trimming the enum is safe, which was checked in the container before
touching anything. Every existing record already used `refugee_household`.

**The adapters and the helm chart keep all four registers.** They are inert
without a connection string, and keeping them costs nothing while reducing
divergence from upstream. `test/test_register_config.py` previously asserted the
two enum copies were equal; it now asserts the Odoo list is a SUBSET of what the
adapters can serve and is exactly `{refugee_household}`, with the reasoning in
the docstring. Fork suite: **37 passed, 1 skipped**.

### A second instance of yesterday's trap

`run.sh`'s `pbms_addon` upgraded **only** `g2p_refugee_programme`. The enum
change rode along (Python loads at process start, and the container is now
recreated when the image changes), but `g2p_registry_addon`'s data - menus,
views, access rows - lives in the database and needs a module upgrade, so the
Farmer / Household / Disability menus survived the first rebuild. It now upgrades
`g2p_registry_type_addon`, `g2p_registry_addon`, `g2p_refugee_programme` in
dependency order, and prints each.

**Verified** on the running stack: `target_registry` offers one value on all five
models that carry it (`program.definition`, `eligibility`/`entitlement`/`priority
.rule.definition`, `bgtask.summary.wizard`); the Registry Models menu holds only
*Refugee Households (RPCMS)*; `ir.model` rows for the three removed models are
gone, as are all view references; the Odoo log lost its three "Model
g2p.register.* has no table" errors, keeping only the refugee one, which is
expected (`_auto = False`). On the real **Create Program** form, clicked through
in headless Chrome, the Base Registry `<select>` now holds one option:
*Refugee Household*.

Note: the Base Registry field is readonly unless the action passes
`program_form_create` in its context, so the dropdown appears on the **Create
Program** button's form and nowhere else - a saved programme shows it as text.

Registry suite unchanged at **175 passed, 6 skipped**.

## 2026-11-19 (later still) — Household Composition moved off the intake form

**Reported:** on the refugee household intake form, the *Household Composition*
section shows four labels — Household size, Children (under 18), Female members,
Male members — and nothing beside them. Three members had just been entered in
the section above. "Is this a bug or is it supposed to be that only?"

**Diagnosis: not a bug, but the form was lying about what it could do.** The four
fields are `widget-readonly` and are filled by `recompute_composition`
(`register_domain/services/domain_services.py`), which runs in `post_ingest` —
after the submission is approved and written to the register. While the form is
open nothing has been counted yet, so the boxes are empty, and there is no way
to say so on the page: `widget-data-helptext` exists in the platform's schema
and is translated by `schemaTranslation.ts`, but **no widget in `ui-widgets`
renders it**, and `TableWidget` does not draw its own `widget-label` either.
Nor could the count be shown live — the widgets have no computed/derived
values, and the staff UI is a platform image we do not build.

So the section could not work on the form, only on the saved record. It now
appears only there.

**Done:**

* `scripts/generate_register_metadata.py` gained a `VIEW_ONLY` section tag.
  A tagged section is emitted into `g2p_register_ui_tab_sections` as before and
  **left out of** `g2p_intake_form_ui_tab_sections` — and `DELETE`d from it,
  because the seed is an upsert and the row an earlier version wrote would
  otherwise linger on every database that had run it.
* `refugee_household_composition_section` tagged `VIEW_ONLY`; metadata
  regenerated; `./run.sh seed` applied to the running stack.

**Verified** in the live registry database: the household intake form tab now
carries four sections (identity, programme, location, members) and the saved
household record still carries five, with composition fifth.

**Tests: 175 → 185 passed, 6 skipped.** Ten new:

* composition is tagged `VIEW_ONLY`; a view-only section is in the record SQL
  and absent from the form SQL; the form SQL `DELETE`s it rather than merely
  omitting it; and **every widget in a view-only section is read-only** — the
  guard against hiding something a user has to type.
* `recompute_composition` counts size, children, female and male from the
  members list and stamps each member with the household's ProGres ID; leaves
  counts posted through the API alone when a household has no member rows; and
  does not fall over on a missing household.
* the wiring, which had no test at all: the household's `post_ingest` and the
  member's `post_ingest` both recount, and a member with no household link is
  skipped.

**Left alone:** `_check_composition` in `intake_validation.py` still validates
size / children / female + male when they arrive. It is no longer reachable
from the staff form, but bulk ingest and the partner API can still post them,
and `recompute_composition` deliberately does not overwrite counts on a
household with no member rows.

**Open:** nothing here. The limitation worth stating to the client is that the
platform cannot show a running count while a form is being filled in; that would
need a change to the staff UI, which is upstream.

## 2026-11-20 — Bulk household import from a CSV

**Asked for** (management, via the user): upload a CSV of refugee households;
two pre-validation checks — the data is in the right format, and everything the
intake form requires is present — before anything is inserted; a table showing
what was imported and how many; then process the entries one by one; and a
sequential ProGres v4 validation over the batch so it is visible which IDs
authenticated and which did not.

### What the platform already had, and why it is not enough

The platform ships a complete import pipeline: `g2p_registry_import_file_
configurations`, `import_file_process_queue`, `import_file_process_log`, an
`import_file_process_worker` that parses CSV/TSV/XLSX/JSON/JSONL/XML, and an
Import button in the staff UI. It was read before anything was designed. It
cannot meet this requirement:

* **No pre-validation.** Each row goes straight to `G2PIngestService.
  ingest_data`.
* **Its per-row log stores a row number and a timestamp.** There is nowhere to
  record *why* a row failed, let alone a ProGres answer.
* **Its `try/except` wraps the whole loop**, so one bad row fails the entire
  file. And ProGres already runs on that path through
  `G2PRefugeeIntakeFormDataService.save_intake_form_submission_with_session`,
  where it **raises** on anything but YES — so a single unknown ID would kill a
  hundred-row import.

So RPCMS adds a staging gate in FRONT of submission, and submits through the
platform's own intake service rather than around it.

### Built

`refugee-extension/src/openg2p_registry_refugee_extension/bulk_import/`

* **`contract.py`** — the CSV contract and gates 1 and 2, with **no database
  and no network**, so a file can be judged before a row is stored. One line
  per person, grouped by ProGres ID: a household needs exactly one HEAD and its
  size is counted from its members, so the members have to come with it.
  Nothing is restated — `NAME_RE`, `SEXES` and `RELATIONSHIPS` are imported
  from the domain service the form itself uses. Checks a single line cannot do
  are done on the group: a household may not disagree with itself across its
  lines, needs exactly one head, and may not list the same person twice.
* **`models.py`** — three staging tables, explicitly not registers:
  `g2p_rpcms_import_batches`, `..._households` (the unit of authentication and
  submission), `..._members` (one per line of the file, with the bad cells).
  Discard a batch and the registry is untouched.
* **`service.py`** — staging, gate 2b (reference checks: programme active,
  partner linked to it, location real, ID not already registered or already on
  a pending submission — one query for the whole batch, not one per row), the
  sequential ProGres pass, and submission.
* **`controller.py`** — nine routes under `/rpcms-household-import`, all behind
  `intakeSubmission:edit`, the same permission the platform's own import
  endpoint uses.
* **`scripts/bulk_import.py` + `./run.sh import ...`** — the same service from
  the command line, because the staff UI is an upstream image we do not build
  and a bearer token is awkward to get by hand.

Design points worth keeping:

* **ProGres UNAVAILABLE is kept distinct from NO.** No answer is not a verdict
  on a refugee, so those rows stay retryable — which is also what lets a file
  be checked offline and authenticated when there is signal, per the client's
  offline rule.
* **Counters are derived from the household rows, never incremented.** A
  counter that is added to drifts the first time a pass is interrupted, and
  this table exists to be believed.
* **Submission goes section by section with a shared `internal_record_id`**,
  exactly as the staff form does. Without the shared id each section save would
  create its own intake row and `_check_programme_and_location` — which merges
  what is already saved with what is arriving — would never see a complete set.
* **A failed submission's half-built draft is deleted**, so nothing orphaned is
  left in the approval queue.

### Four traps, all now in HANDOVER §7

1. **A controller mounts nothing until `post_init()` is called.** The nine
   routes existed as methods and appeared in no OpenAPI document.
2. **A primary key's `default=` is applied at flush**, so the children written
   in the same block got a null parent id.
3. **Importing an extension submodule by its real name while the platform uses
   its `openg2p_registry_extensions` alias loads it twice**, declaring every
   SQLAlchemy model twice: *"Table 'g2p_register_assistance_ledger' is already
   defined for this MetaData instance"*. This was a fault in the verification
   harness, not the product, but it costs an hour to recognise.
4. **The database pool is two connections wide.** The submit loop held a
   session open across every submission; each submission needs several of its
   own, so the cleanup that deletes a half-built draft failed waiting for a
   connection the loop itself was holding — and left four orphaned drafts in the
   approval queue. Both passes now read what they need, close the session, and
   then do the work. Verified: zero strays afterwards.

### Verified against the live stack

Driving the real service against the real database and the real ProGres mock,
with a CSV built to fail in six different ways:

* gates 1 and 2 named every bad cell with its line and column, including a
  malformed ProGres ID, a `31/03/2027` date, a name with a digit, `M` for sex,
  `abc` for age and `BOSS` for a relationship;
* gate 2b refused an unknown programme and a location Master Data does not
  know, and resolved each good location's full parent chain from PBMS;
* **gate 3 ran sequentially and did not abort**: two IDs YES, `UGA-00999999`
  NO, and the pass continued past the NO;
* submission reached the real validation and was refused with
  *"PRG-2026-010 is not a refugee programme in PBMS"* — correct, because this
  environment currently has no programmes. **That last hop, to SUBMITTED, is
  the one thing not yet seen green**; it needs `./run.sh demo-seed` or steps
  1–5 first.

Verification artefacts removed afterwards: 4 draft submissions and 5 staging
batches. The user's own two submissions were not touched.

**Tests: 185 → 229 passed, 6 skipped.** 44 new, in
`tests/test_bulk_import.py`. The ones that matter most hold the CSV contract
against the intake form's own metadata — every required widget on the form is a
required column, every members-table column is in the CSV, the ProGres ID
pattern is the form's pattern, the sex and relationship vocabularies are the
form's, and **no column is a server-owned field**, so an import cannot assert
its own ProGres outcome. One real bug was found by a test: line numbers drifted
after a blank line, because `enumerate()` numbered the rows `DictReader`
returned rather than the lines of the file.

### Open

* **No staff-UI screen.** API + CLI only. The next step, if management wants a
  screen, is either a small operator page served by this extension or an RPCMS
  import screen upstream; the service layer is ready for either.
* ProGres is called twice per household — once in gate 3, once again when the
  submission is saved. For a mock that is free; against a real ProGres it is
  worth deciding whether the staged answer may be reused, which is a policy
  question about how fresh an authentication must be.

---

## 20 November 2026 — the import gets screens, and the programme leaves the CSV

Two things the client asked for after seeing the import: **support from the
UI** (download the template, then the rest of the flow in the same place), and
**the programme section out of the CSV**, because it "can't be taken in that
csv" and "needs to be mapped later in a separate screen".

### The staff UI is built from source here. I had this wrong.

The previous entry says there is no screen because "the staff UI is an upstream
image we do not build". That is true of the published deployment and **false of
this stack**: the running container is `func-gate-rp-staff-ui`, built by the
platform's own functional gate from `dev/ref-stack/registry-platform/ui/staff-ui`.
A no-op rebuild proved the point — `npm ci` CACHED, every layer CACHED — so a
source change costs one Next build, about a minute.

So the screens are real screens, in the staff portal, where someone registering
a household will look for them.

`refugee-registry/ui/` is an **overlay**, not a fork. `./run.sh ui` copies the
platform UI into `.ui-build/`, lays our tree on top and builds
`refugee-registry-staff-ui:local`, which takes port 3000 (the platform's own UI
is stopped — the same pattern already used for `staff-api`, which holds that
network alias). The platform checkout is never written to.

**Exactly one upstream file is replaced**: `useRegisterIntakeMenuItems.ts`,
which gains one menu group beside the existing *Import from file*. Keeping it to
one file took a deliberate retreat: a new `rpcmsImport` icon key would have
dragged in `RegisterIntakeMenu.tsx`, whose icon map is a `Record` over that
union, so TypeScript would fail the build on the missing key. The group reuses
the `importFile` glyph.

Everything else is new and collides with nothing: the two screens under
`app/[locale]/rpcms-import/`, the API pass-through at
`app/api/rpcms-import/[...path]/route.ts`, and `features/rpcms-import/`.

`proxyToBackend` could not be used: it forces POST, wraps the body in the
G2PRequest envelope and reads the reply as JSON, and this feature needs a GET of
a table, a multipart upload and a `text/csv` download. The pass-through forwards
the method, body and status unchanged and adds the session from the httpOnly
cookies via the platform's own `requireAuth`.

Both passes are driven **one household at a time from the browser** — the screen
calls the API with a limit of one, redraws, and goes round again, with a Stop
button and a running count. That is what makes "sequential" something an officer
can watch rather than a claim in a log.

### The programme left the CSV, and took four checks with it

`programme_code` and `registered_by_partner` are now `MAPPED_ON_SCREEN`: chosen
once per upload from what PBMS publishes, with the partner list filtered to the
chosen programme's linked partners, so an invalid pair cannot be picked. A file
that still carries either column is refused **by name** — an older template
deserves "remove it, it is chosen here", not "unknown column".

The client's reasoning was right and the code now says why: a partner filling a
spreadsheet in a settlement cannot know a PBMS programme code, and "is this
partner linked to this programme" is not a question one cell can answer.

Making it a step rather than a column turned out to be worth more than the
tidiness. The mapping is the natural place for every check that was otherwise
going to fail one household at a time at submission, so it now also checks:

* the pair is linked in PBMS;
* the partner **may operate at all** by the registry's own rule — the same
  `partner_blockers` the submission applies, so the answers cannot differ;
* every household's location is **inside the programme's target area**.

That last one was found by the verification, not by design: a West Nile file
mapped to a South Western programme used to pass staging, spend a ProGres call
per household, and then fail at submission with *"That location is outside
PRG-026-001's target area"* — one household at a time. It is now one check at
mapping time, before ProGres is troubled at all.

Because a mapping is a **decision**, the check withdraws its own verdict: issues
are tagged `check: "target_area"`, every mapping call clears its previous ones
first, and a household whose only problem was the programme becomes valid again
when a different programme is chosen. It only touches households that have not
been to ProGres yet — an answer already given is about the person, and is not
the mapping's to undo.

Also: "is this a refugee programme" has **two** definitions in PBMS
(`is_refugee_programme` and `target_registry = 'refugee_household'`), and
`check_programme` — the thing that finally accepts or refuses — uses the second.
The programme list now requires both, so the screen cannot offer a programme the
submission would then refuse.

### SUBMITTED, at last — and what was hiding behind it

The previous entry left one hop unverified. It is green now: **2 households
submitted**, as FINAL/PENDING submissions with their members, through the
platform's own intake service, against the user's own `PRG-026-001` /
`PRT-412900`.

Getting there found a real defect in the CLI. `./run.sh import submit` had never
worked: the script set up a database engine but never built the **component
registry**, so `G2PIntakeFormDataService.get_component()` returned `None` and
every household failed with `'NoneType' object has no attribute
'create_submission'`. The earlier session's "submit reached the real validation"
came from an ad-hoc harness that did run the initializer, not from the CLI.

Fixing it walked straight into the alias trap from both sides. Without the alias:
`No module named 'openg2p_registry_extensions'`. Aliasing *after* the script had
already imported the extension by its own name: *"Table
g2p_register_assistance_ledger is already defined for this MetaData instance"*,
because the submodules were then loaded twice under two names. The script now
does what `main.py` does — aliases on its first line, before any other import,
and refers to the extension only as `openg2p_registry_extensions`. HANDOVER §7's
claim that "in a stand-alone script either name is fine" was too generous and
has been corrected.

The failed attempts left **4 empty DRAFT submissions**, because the
`delete_submission` in the failure path is broken by exactly the things that
broke the save — an import error breaks both. The cleanup already logged
`ORPHANED DRAFT`; it now also names the orphan's id in the error recorded
against that household, so it is findable rather than merely logged. The four
were removed through `delete_submission`, not with SQL.

One more wording fix found by the same failure: after every household failed to
submit, the next step still read "2 authenticated households ready to register.
Run submit" — which is how an officer runs the same pass forever. It now names
the failures and says to fix what each one reports.

### Verified

* gates 1–3 on a deliberately broken file: `'M' is not a sex` at line 7,
  `UG-XX-NOWHERE-Z9` is not a location at line 8, both per line and per column;
* `authenticate` **refused before a programme was chosen** (409), which is the
  ordering the design depends on;
* an absent programme and an unlinked partner both refused by name, each
  listing what is actually available;
* a West Nile file mapped to the South Western programme: all households
  INVALID at mapping, with the reason, **no ProGres call made**; mapping again
  produced exactly one issue, not two;
* ProGres sequential with `--limit 1`, resumable, 2 YES and `UGA-00402277` NO
  (inactive in the mock), the pass continuing past the NO;
* `submit` → 2 SUBMITTED, 4 member rows, **0 orphaned drafts**;
* the 10 API paths present in the staff API's OpenAPI document; both UI pages
  render (200) and both UI API routes refuse without a session (401).

**Not verified: a logged-in click-through of the screens.** Posting credentials
to Keycloak was blocked by the sandbox classifier, and I did not work around it.
Everything up to the session boundary is checked on both sides; the clicking
itself is the user's to do.

**Tests: 229 → 235 passed, 6 skipped.** The drift guard got stronger rather
than weaker: every field the form requires must now be supplied by the CSV **or**
by the mapping step, and `MAPPED_ON_SCREEN` is held to a promise in both
directions — each entry must really be required by the form (or the screen asks
for something nothing needs) and must really be absent from the CSV (or the file
and the screen would both set it and quietly disagree).

### Open

* **A logged-in pass over the screens**, including the template download, the
  programme dropdown and both sequential buttons.
* ProGres is still called twice per household — once at gate 3, once when the
  submission saves. A policy question about how fresh an authentication must be.
* The import maps **one programme per file**. The data model already allows a
  per-household override (the columns are on the household rows); if a partner
  really does submit files spanning two programmes, that is where it goes.
* Labels are English fallbacks via `t.has(key) ? t(key) : '…'`. The keys are all
  `rpcms_import_*` and can be seeded into `registry_languages` whenever
  translation matters.

---

## 23 November 2026 — "Import from file" is drawn twice

The client: *"it's not wired to that button 'Import from file', in the create
new submission screen"*. Correct, and the reason is worth recording.

That menu exists in **two** components, and I had patched one:

| Component | Draws | Screen |
|---|---|---|
| `features/register/hooks/useRegisterIntakeMenuItems.ts` | the register's ⋯ menu | `/register/<register>` |
| `components/ui/AddNewDropdown.tsx` | **Create new submission** | `/intake-form/<register>` |

Both read the same `useImportFileConfigs()` hook, and
`g2p_registry_import_file_configurations` is **empty** — so on the screen the
client was actually using, *Import from file* said "No options available"
while a separate RPCMS group sat in a menu on another page.

Two changes:

* `AddNewDropdown.tsx` is now the second (and last) patched upstream file. Its
  IMPORT_FILE section lists the RPCMS entries above whatever is configured, and
  the "no options available" branch now fires only when there really are none.
* The entries moved **inside** the existing *Import from file* group in both
  components, instead of the separate "Import households from CSV" group the
  register menu had. For this register the staged import IS its import from
  file, so it belongs behind that button rather than beside it.

Deliberately **not** done: seeding a `g2p_registry_import_file_configurations`
row. A row there is what makes the button work for the platform — and every row
opens `ImportModal`, which hands the file to `import_file_process_worker`. That
would wire the button to the pipeline the whole feature exists to avoid.
A configured row still works if one is ever added; the RPCMS entries sit above
it.

Untouched on purpose: `configuration/registers/[registerId]/page.tsx`, which
also opens `ImportModal`. That is the admin screen for managing those
configuration rows, not a way in to importing.

Verified: both patched components ship in the built bundle
(`intake-form/[type]/page.js` and `register/[type]/page.js` both contain the
entries), and both pages render 200. A logged-in click-through is still the
client's to do — posting credentials to Keycloak remains blocked here.

---

## 23 November 2026 — AWE_BEARER_TOKEN_REQUIRED, and a worse bug behind it

The client uploaded the template from the UI, mapped it, authenticated it, and
got `AWE_BEARER_TOKEN_REQUIRED` (`AWE-ERR-008`) on *Register for approval*.

**Cause.** `finalize_submission` is where a submission's AWE approval request
is started, and `start_intake_submission_workflow` does
`token = self._require_bearer(bearer_token)` — **no service-token fallback**,
unlike `start_change_request_workflow`, which has
`skip_awe_when_token_missing`. The platform's own finalize endpoint passes
`bearer_token=bearer_from_request(request)`. The bulk import called
`finalize_submission(submission_id, finalized_by=...)` and passed no token, so
with `AWE_ENABLED=true` and a policy applying, every household failed.

**Fix.** The controller now takes the caller's token the same way the platform
does — `bearer_from_request(request)` plus `requester_sub_from_request(request)`
— and `submit` threads both to `finalize_submission`. The staff user's own
token is also the right one on the merits: AWE records who asked, so a bulk
import stays auditable. `_who()` now uses the platform's
`preferred_username_from_request` instead of poking at `request.state` by hand.

### The worse bug behind it

The CLI's `submit` had appeared to work on 20 November. It had not. Its
container has no `REGISTRY_STAFF_PORTAL_API_AWE_*` variables, so
`awe_enabled` was false, `start_intake_submission_workflow` returned early, and
the two submissions it created were **FINAL/PENDING with `awe_request_id`
NULL** — no approval task, nothing able to approve them, and nothing to say so.
A silent skip is worse than the client's error: the error at least stopped him.

So the service gained `approval_workflow_note()`, which the CLI prints before
submitting:

* AWE unconfigured in this process → "submissions will be created with NO
  approval request … Submit from the staff UI for a real approval."
* AWE enabled but no token obtainable → "every household will fail with
  AWE_BEARER_TOKEN_REQUIRED."

`_awe_bearer()` prefers the caller's token and falls back to
`MasterDataClient.get_staff_access_token()`, the client-credentials token the
platform itself uses for unattended work. **That returns None in this stack** —
no `master_data_*` auth settings exist — so the fallback is there for a real
deployment, not a trick that makes the CLI work here. When there is no token at
all, the platform's own error stands rather than being papered over.

The two unapprovable submissions were deleted through `delete_submission`. Only
the client's own partner (APPROVED, with an AWE request) and his own household
draft remain.

### What the client's file also showed

The template's own example rows are West Nile (`UG-WN-YUM-BDB-Z1`), and
`PRG-026-001` targets South Western — so two of his three households were
correctly marked outside the target area at mapping, and only `UGA-00447781`
(`UG-SW`) reached submission. The target-area check did its job; the template
is simply written for a different programme than the one in his PBMS. Worth
deciding whether the generated template should carry no example rows at all, or
rows the demo seed guarantees are inside its programme's area.

**Tests: 235 → 238.** The new ones hold the token to its route with a
recording stand-in for the intake service: the staff token and the requester
reach `finalize_submission`, every section is saved before finalizing, and a
caller's own token is never silently replaced by a service token. The first of
those fails against the old code, which is the point.

### Open

* A logged-in retry of *Register for approval* on the client's batch — the
  SUBMIT_FAILED household stays submittable, so pressing it again is the test.
  Still cannot be done from here: posting credentials to Keycloak is blocked.
* The CLI cannot produce a real approval in this stack at all. If unattended
  imports are ever wanted, that needs client-credentials settings for
  master-data auth, and then `_awe_bearer`'s fallback starts working.

---

## 23 November 2026 — docs cleaned up; knowledge-transfer set written

**Cleanup.** Nothing is in git, so `docs/` was first archived whole to
`~/rpcms-docs-backup-2026-11-23.tar.gz` (sha256 in `.sha256` beside it; the
archive was extracted and diffed byte-for-byte against `docs/` before anything
was removed). Removed: `gen1-inventory.md` and `gen1-keep-remove.md` (the Gen 1
removal audit, finished on 13 Nov), the 17 Nov progress deck
`RPCMS on OpenG2P Gen 2 - Build Understanding.pptx` and its generator
`.deck-source.js`. HANDOVER §6 had called that deck "the client's own"; it was
generated in an earlier session.

Kept, because something live depends on them: `DECISIONS.md` (cited by code in
12 places), `PINS.md` (named by the compose file and a test's failure message),
`gen1-reuse-notes.md` (the rationale cited by the ledger and referral models),
`WORKLOG.md`, `HANDOVER.md`, and the client's `.docx` with its `.md` extraction.
`PINS.md` now marks the farmer-registry clone as removed (19 Nov) but keeps its
SHA, which §2 cites.

**`docs/kt/`** — thirteen documents: index; overview and starting points;
containers, networks, volumes and `run.sh` function by function; every database
and table; the registry extension file by file, including the by-name contract
the platform resolves; registry execution traces (boot, partner, approval,
ingest, MoU, household, bulk import); PBMS module by module; PBMS traces
(programme, partner gate, eligibility, cycles, entitlements, Master Data
publication, location sync); the registry ↔ PBMS integration map; the UI
overlay and its auth chain; mocks; tests, scripts and pins; a debugging playbook.

Facts established while writing it that were not written down before:

* `post_ingest` runs in the **celery worker**, which resolves our domain
  services by name but never constructs our Initializer — so the intake override
  and the bulk-import service do not exist in that process.
* `beneficiary_list.py`'s `action_approve_stage` override is the code that
  actually enforces "never pays": it refuses to approve a refugee disbursement
  list. The unreachable Bridge URL is the second line, not the first.
* The PBMS fork's tests had no documented local runner. They pass (41) inside
  `refugee-pbms-celery:local`; the command is in kt/11.
* Eleven stale comments, dead paths and half-wired features are listed in
  kt/12 §5 — among them `connectors/base.py` documenting `RPCMS_*` variables the
  code does not read, a `db-seed` Dockerfile that copies a directory that does
  not exist, and PBMS's `g2p_pbms.staff_portal_api_url` being unset.

`CLAUDE.md` and HANDOVER now point at `docs/kt/00-INDEX.md`. No code was changed.

---

## 24 November 2026 — `./run.sh` was quietly reverting the staff UI

The client reported the CSV import and *Download CSV template* entries gone from
the UI, and asked whether something had been changed or reverted.

Nothing was. All 15 overlay files were intact, both patched upstream files still
carried their `RPCMS:` markers, and `refugee-registry-staff-ui:local` still
contained the built strings. **The code was fine; the wrong container was
serving port 3000.** `func-gate-rp-staff-ui-1` (the platform's stock UI) had been
restarted ~6 minutes earlier, while `refugee-registry-staff-ui` had been down for
16 hours; the rest of the `refugee-registry` project had started 7 minutes
earlier — the signature of a plain `./run.sh`.

**The bug, in `run.sh start()`, mine from 20 Nov.** Three steps that each look
reasonable:

1. the build step begins with `docker compose -f docker-compose.yaml down
   --remove-orphans`, which removes **every** container in the project including
   the `ui`-profile staff-ui;
2. the `docker compose up -d` that follows does not pass `--profile ui`, so ours
   is never recreated;
3. the UI step then tested `docker ps | grep -qx refugee-registry-staff-ui` and,
   finding nothing running, took the `else` branch and restarted the platform's
   stock UI.

So **every `./run.sh` handed :3000 back to the stock UI**, silently. The guard
I wrote on 20 Nov was meant to stop the two UIs fighting over the port; it
tested the one condition that is never true at that line.

**Fix.** The decision is now made on the **image**, not on what happens to be
running: if `refugee-registry-staff-ui:local` exists, stop the platform's UI and
`up -d --profile ui staff-ui` (then restart it, since it caches the staff-api
address); otherwise restart the platform's. Once `./run.sh ui` has been run, the
RPCMS screens now survive every stop/start and every reboot.

`./run.sh status` also prints which UI holds the port and whether the import
screens are therefore present — the missing signal that made this invisible.

**Verified** by re-running the exact command that caused it: after a full
`./run.sh`, `:3000` is `refugee-registry-staff-ui`, status says so, and
`/en/intake-form/refugeehousehold`, `/en/register/refugeehousehold` and
`/en/rpcms-import` all return 200 with `/api/rpcms-import/batches` returning 401
(the session guard). Documented in kt/02 §run.sh step 11, kt/09 §Who owns port
3000, HANDOVER §7 and the demo guide's troubleshooting table. No application code
changed.

---

## 24 November 2026 — PBMS notification panels: sticky, and an invisible close button

The client's screenshot showed three toasts stacked down the right of the PBMS
programme page — two blue "Sent to PBMS…" and one amber "PBMS is still
computing entitlements." — with no close button and no sign of going away.
Two separate bugs that looked like one.

**1. They never closed. Ours.** `_notify` in
`g2p_refugee_programme/models/program.py` passed
`"sticky": kind != "success"`, so every info and warning toast was permanent
while only success ones auto-closed. Odoo closes a non-sticky notification
after 4 s (`AUTOCLOSE_DELAY` in `web/static/src/core/notifications/notification_service.js`)
and **freezes that timer while the pointer is over it**, so a message still
stays up as long as it is being read — sticky bought nothing and cost a panel
per button press for the rest of the session. `_notify` now takes
`sticky=False` and passes it through; a caller can opt in deliberately. All
eleven call sites pass at most two positional arguments, so the new parameter
cannot be hit by accident.

**2. The close button was INVISIBLE, not absent.** Odoo's own template always
renders `<button class="o_notification_close">`. Zooming into the screenshot
showed the real cause: the toast bodies are **white with a coloured left
border**. Odoo 17 draws them as `o_notification border border-info|warning|…`,
but `pbms_theme_extension/static/src/css/style.css` colours
`.bg-success/.bg-info/.bg-warning .o_notification_body` — `bg-*` classes from
an older Odoo that match nothing now. The body therefore stays white while the
same file forced `.o_notification_close { color: #ffffff !important }`: a white
X on white. Every PBMS toast has been closable all along; nobody could see how.
Now navy `#2a477a`, the theme's own text colour, marked `RPCMS FIX:`.

**3. The theme was never upgraded.** `run.sh pbms_addon` upgraded three addons
and skipped `pbms_theme_extension` — the fourth in the image. Its CSS and JS
are assets, and Odoo only rebuilds a bundle when the owning module is upgraded,
so a theme fix would have sat in the image unused. It is now in the list, and
the comment above it says why. This is the same class of bug the comment
already described for the registry addons.

**And the compiled bundle still had to be cleared.** After the upgrade,
`web.assets_web.min.css` was still being served with the old white rule. Clearing
it the way Settings › Technical › *Regenerate Assets Bundles* does — unlink every
`ir.attachment` whose `url` is `/web/assets/%` (14 of them) — made Odoo recompile
on the next load.

**Verified end to end, not by assumption.** The running container's
`program.py` carries `sticky=False`; the backend page's stylesheet hash changed
(`b381f81` → `7720bf9`), and fetching that exact URL returns
`.o_notification_close, .o_notification_close:hover{color: #2a477a !important; …}`.
PBMS data survived the rebuild: `PRG-026-001` ACTIVE, 1 result, 1 entitlement,
1 cycle. The PBMS fork's 41 tests pass. The session cookie used for that check
was deleted afterwards.

Documented in HANDOVER §7 (two new traps), kt/06 §3.4, kt/07 and a new
**kt/12 §4 "An Odoo CSS/JS change does not show up"** with the three steps and
how to verify what is actually served; kt/12's "Inconsistencies" section is now
§6, and its PBMS symptom table gained two rows.

---

## 24 November 2026 — the import takes ANY csv, and the ID label loses "ProGres"

Two requests. The small one first.

### "change the progress id label to id only"

`progres_id`'s label is now **ID** on the intake form, in the saved record's
search column and filter, and in `registry_languages`. The helptext under it
still says where the ID comes from ("UNHCR ProGres v4 must authenticate it…")
and the format message still names ProGres, because those explain rather than
label. Regenerated, seeded, verified in the stored `section_ui_schema`.

### "the csv template should be generic, validated through a schema, then fed
### to the config"

Three readings, materially different in size, so I asked. The client chose
**any CSV plus a mapping screen**.

**The import no longer has a column list.** It has two halves:

* **`bulk_import/fields.py` (new)** derives the mappable fields from
  `g2p_register_sections.section_ui_schema` — the same JSON the staff form
  renders. Each widget becomes an `ImportField` carrying id, label, required,
  kind, allowed values, pattern **and the form's own `patternMessage`**.
  Readonly widgets are excluded (a column for one would let a partner assert
  its own ProGres outcome), as are the programme and partner, and VIEW_ONLY
  sections never reach it. A `table` widget expands into per-member fields; the
  `geo-hierarchy` widget becomes the single `location_code`. `GROUP_BY` holds
  the one thing a form cannot express — which field groups lines into a record.
  Verified against the live form: 7 fields, exactly the old hard-coded list.
* **`contract.py` (rewritten)** is now `read_any_csv` (shape only) →
  `suggest_mapping` → `check_mapping` → `check_values` → `group_records`. The
  rules come from the field specs. `EXTRA_RULES` holds the two things the form
  schema does not declare — the name pattern and the age range — imported from
  the domain service the form itself validates with, so they cannot drift.

**The flow gained a step**: `UNMAPPED` → *match columns* → `STAGED` → *choose
programme* → `MAPPED` → ProGres → submit. Two different things were already
called "mapping"; the states and the screen labels now say which.

Supporting pieces:

* the batch keeps `raw_csv`, `headers` and `column_mapping`, so a mapping
  noticed to be wrong **after** seeing the first errors can be corrected and
  re-applied without asking the partner for the file again. Re-applying
  replaces everything the previous mapping staged, and is refused once anything
  has been submitted — by then it is a real submission and the file no longer
  owns it;
* `g2p_rpcms_import_mappings` remembers a confirmed mapping, keyed on a
  **digest of the header row** rather than on a partner: at upload time nobody
  has said which partner the file is for, but the header row is already there
  and is what identifies "a file like this one";
* `ColumnMapper.tsx` is the screen: one row per field, a dropdown of the file's
  columns, **a sample of that column's values beside it**, a column already in
  use offered as disabled, required-but-unmatched fields outlined, and Apply
  disabled until they are matched;
* the CLI gained `import fields` and `import columns <batch> [field=column …]`.

**Verified end to end with a file that shares no column name with RPCMS**
(`Household Ref, Zone Code, Card Expiry, Full Name, Gender, Years,
Relationship`): uploaded as UNMAPPED with 0 matched; matched by hand; 5 lines →
4 households; `male`/`female` accepted case-insensitively; the three bad rows
reported against the partner's own columns — *"line 5 [Gender] 'M' is not one
of the values Sex accepts: FEMALE, MALE"*, *"line 6 [Full Name] 'Sarah 2 Ajok'
does not look like a name"*, *"line 6 [Years] An age of 200 is not possible"*.
Then programme → ProGres (2 YES) → **2 SUBMITTED**. Re-uploading the same file
came back **7/7 pre-matched** from the remembered mapping, and re-matching
after submission was refused.

**Tests: 235 passing**, `test_bulk_import.py` rewritten around the new design.
The drift guard is stronger for being inverted: instead of "every required form
field is a required CSV column", it now asserts that every field the form
requires is either mappable or chosen on screen, that no readonly widget is
mappable, that the vocabularies and the ID pattern **and its message** come
from the form, and that the generated template maps onto itself exactly. While
rewriting I dropped eight tests, including the AWE-token ones added yesterday;
they are restored.

An earlier `./run.sh test` was green at 226 while those eight were missing —
a reminder that a green suite only means the tests that exist pass.

Docs: kt/03 (new table and batch columns), kt/04 §10 (fields.py, the rewritten
contract), kt/05 Trace F (rewritten), kt/09 (ColumnMapper), HANDOVER §5 and the
demo guide.

## 24 November 2026 — reset-demo leaves nothing behind; the programme moves out of the import and onto its own screens

Three things, in the order they were asked for.

### 1. `reset-demo` was not resetting the import screen

After a full `./run.sh reset-demo --yes` the CSV import screen still listed
uploads from 20 November. The cause was plain once looked at: `reset_demo.py`
wiped the 21 register tables and a list of platform tables, and **RPCMS's own
four import tables were on neither list** — 20 batches, 21 staged households,
39 members and 2 remembered column mappings survived every reset the project
has ever run.

Fixed, and then made harder to repeat. The wipe now covers
`g2p_rpcms_import_*` and `g2p_rpcms_assignments`, plus the platform's runtime
leftovers (the dedup result tables, the score and export queues, the
authentication rows, the incoming/outgoing data-exchange rows). More
importantly a full reset now ends with a **sweep**: it reads every table in the
registry database from `information_schema`, counts the ones outside an
explicit `KEPT_TABLES` allow-list, and prints anything still holding rows. A
table added by a platform upgrade or by a new RPCMS feature is swept in
automatically, so the next time this happens it is a warning on the console
rather than stale rows on a screen three demos later.

Also removed: the remembered column mappings. A mapping is something a previous
demo taught the system; a fresh system must not already know it.

Verified: dry run listed exactly those four tables, `--yes` removed 82 rows,
the sweep reported clean, and `./run.sh import list` came back empty.

### 2. A mock of the AMP section, for sign-off

`docs/proposals/amp-pbms-mock.html` — a single self-contained page, drawn to
match the live PBMS screens, showing the proposed **AMP (Aid Management
Platform)** section. **Four steps**, navigable, with `#1`…`#4` opening it on a
step for presenting:

1. **AMP records** — four columns only: reference, donor, commitment, status.
   Rows are clickable.
2. **One AMP record** — the detail screen. Commitment at the top, then
   *assigned* and *delivered* read back from RPCMS, with the programme drawing
   on it listed underneath. This is where "how much of this commitment has been
   used?" is answered.
3. **New AMP record** — a donor name and an amount; the reference is generated
   on save. Saving really does add a row to step 1.
4. **Programme → AMP** — the one new *Funding* group on the existing programme
   form, where a programme picks up a record and gets its budget *and its donor*
   from it.

The record format and the vocabulary come from the existing demo deck
(`AMP-UG-2026-00731`, donor, commitment, disbursed to partner, target
households), so it reads as a continuation of what has already been shown. One
open question is called out on the page itself in the stakeholder's own terms:
whether the real integration will **pull** commitments from AMP or **push**
expenditure back to it.

Three rounds of review on the day narrowed the record to what it is above, and
each narrowing is a modelling decision rather than a smaller form:

- **Implementing partner removed.** An AMP record names *money*; who delivers
  where is already decided by the partners linked to the programme that draws on
  it. This also dissolves the consortium question the page had raised — a
  commitment delivered by several partners needs no second AMP record.
- **Spending moved off the list and onto the record.** The list answers only
  *what was committed, by whom, is it live*. Commitment against expenditure is a
  question about one record, so it is answered on that record, where the
  programme, the households reached, the assigned total and the delivered total
  sit on one screen. Nothing there is typed: it is read back from what RPCMS
  records. *Delivered* means **recorded as delivered by the partner** — RPCMS
  still never pays.
- **Donor is a free-text field, not a dropdown.** A dropdown implies a donor
  code list in Master Data that OPM does not have and cannot be given — a new
  donor can appear at any time. The name typed here is what the programme then
  displays as its donor, so the list exists in practice without having to be
  maintained up front.
- **Funding window dropped entirely.** Not captured, so not shown anywhere.

Nothing is built in PBMS yet; that is the point of asking first.

### 3. The programme is no longer part of registering a household

The import had a gate `2c`: a programme and a registering partner chosen once
for the whole upload, written onto every staged household. It is gone. The
reason it was wrong is the reason this system exists: **one file is routinely
split between several partners by location**, and the decision is often taken
days after the file arrives — sometimes about households that never came from
a file at all. Forcing one pair onto a whole upload made the coordination
system unable to express coordination.

**The import now ends at ProGres and submission.** A household reaches the
register with `programme_code` and `registered_by_partner` empty, and that is a
legitimate state: `domain_services._unassigned` lets a submission through with
neither, while still refusing *half* of the pair, which is a half-made decision
rather than a postponed one. The form's programme section is now optional
rather than required, so a field officer who does know the programme can still
fill it in.

**Two new screens over the register**, `ext/assignment/`:

* **To a partner** — the pool is every ACTIVE household with no partner,
  whatever brought it in. Only the registry's own rule applies
  (`partner_blockers`), checked once for the whole run so a blocked partner
  refuses all of it rather than half.
* **To a programme** — the partner comes first and the programme list follows
  from it, because PBMS decides which programmes a partner is linked to. The
  target area is checked **per household**: one outside it is skipped and named
  while the rest go through.

**The location filter looks both ways, and that is the part worth remembering.**
A household may be recorded at any level — one file gives a village, the next
only the region. So a filter on `L` matches a household at or *below* `L` (a
JSONB containment test on its own hierarchy) **or** at or *above* it (its
location is one of `L`'s ancestors, resolved once from PBMS). Only the first is
obvious. Without the second, a zone filter returns nothing for a file that gave
no zone, which is most of them.

The register row is written in place. That is deliberate and it is the pattern
this extension already uses for values the registry derives rather than a
reviewer types (`recompute_composition`). An assignment is not a correction of
what the household told us; it is OPM recording a decision *about* it, so it
does not go through the change-request and approval machinery that exists to
protect the household's own data. The audit trail is a table of its own,
`g2p_rpcms_assignments` — one row per change, with what it was before. Not the
platform's register history: a history row belongs to a change request, and
inventing one would have put a fabricated approval in the register's audit
trail.

Removed with the gate: `map_programme`, `programmes`, `_target_area`, the
`MAPPED` batch state, the batch's and household's `programme_code` /
`registered_by_partner` columns, `POST /batches/{id}/programme`,
`GET /programmes`, `ProgrammeMapper.tsx`, and `./run.sh import map` /
`import programmes`. The model columns are gone; an existing database keeps
them, empty and unread, because `create_migrate` never drops a column and
dropping one by hand would be the only destructive step in an otherwise
additive migration.

**The demo seed now sets this up.** `PRT-812045` (Bidibidi Youth Empowerment,
already in the mock data as a compliant spare) is loaded READY and linked to
`PRG-2026-001` alongside `PRT-412900`, so one programme has two partners.
`UGA-00500015`–`UGA-00500024` are seeded as ten **unassigned** households on
purpose with uneven locations — five with a zone, three with only "Bidibidi",
two with only "Yumbe" — because a demo in which every household had a zone
would never show the filter doing its job. The free `UGA-006…` range is
untouched; four new seeded IDs were added to the ProGres mock instead.

**Verified live, end to end.** Filtering the pool on Bidibidi Zone 1 returned
7 of 10 — the two in Zone 1 plus the five recorded more coarsely, and correctly
not the Zone 2 and Zone 4 ones. Those 7 went to `PRT-812045`, leaving 3, which
went to `PRT-412900`. Assigning to a blocked partner was refused whole with the
reason. Registering `PRT-812045`'s 7 under `PRG-2026-001` assigned 5 and
refused the two recorded only as "Yumbe" individually — *"outside
PRG-2026-001's target area (West Nile › Yumbe › Bidibidi)"*. A programme the
partner is not linked to was refused by name. PBMS then reported
`rpcms_household_count` 13 (was 8) for `PRG-2026-001` with a next step of
*re-run eligibility*, which is the proof that assignment feeds PBMS with no
further wiring. Separately, a partner CSV with foreign column names uploaded,
matched and authenticated with **no programme step anywhere**, and was
discarded afterwards.

**Tests: 251 passing** (`test_assignment.py` is new, 13 of them), covering the
half-a-decision rule, that the approval gate skips an unassigned household, the
two-way location filter, a location PBMS does not know, and the up-front
refusals. `test_bulk_import.py` gained a test that the programme section is
**never** submitted — the sections saved are exactly `hh_identity`,
`hh_location`, `hh_members`.

Also added `./run.sh assign` (`overview`, `partners`, `locations`, `pool`,
`to-partner`, `programmes`, `held`, `to-programme`, `history`), which drives the
same service the screens do and is how the above was verified.

Docs: kt/02 (`run.sh assign`, the reset sweep), kt/03 §2.6–2.7, kt/04 §10 and
the new §10b, kt/05 Trace F rewritten and **Trace G added**, kt/08 (the loop
now has steps 6b and 6c), kt/09, kt/10, kt/11, HANDOVER §5, the demo guide
(a new *Assigning households* section) and `ui/README.md`.

**Not verified by me:** the two new screens have been checked as built routes
(`/en/rpcms-assign/partner` and `/en/rpcms-assign/programme` both 200, the API
proxy 401s unauthenticated as it should) and through the API and CLI they
drive, but not by clicking through them logged in — posting credentials to
Keycloak is blocked in this sandbox.

## 24 November 2026 (later) — the AMP section, built in PBMS

The client reviewed `docs/proposals/amp-pbms-mock.html` twice more, approved it
("the current version looks fine of this AMP, we can implement it"), and the
section was built. The mock page now carries a banner saying it is the record of
what was agreed; the real screens are the system's own.

### What the two review rounds changed

- **Implementing partner removed from the AMP record.** An AMP record names
  *money*; who delivers where is already decided by the partners linked to the
  programme drawing on it. This also dissolved the consortium question the mock
  had raised — a commitment delivered by several partners needs no second
  record.
- **Spending moved off the list and onto the record.** The list answers only
  *what was committed, by whom, is it live*: reference, donor, commitment,
  status. Commitment against expenditure is a question about one record, so it
  is answered on that record.
- **Donor is free text, not a dropdown.** A dropdown implies a donor code list
  in Master Data that OPM does not have and cannot be given, since a new donor
  can appear at any time. The name typed here is what the programme then shows
  as its donor.
- **Funding window dropped entirely** — not captured, so not shown.

### What was built

`rpcms-pbms/odoo/g2p_refugee_programme/`:

| File | What it adds |
|---|---|
| `models/amp_record.py` (new) | `g2p.amp.record`: donor, commitment, draft/committed/closed, generated `name`. Computes assigned, delivered, uncommitted, households reached and a one-line `usage_note`. Refuses to be deleted, closed or set back to draft while a programme uses it |
| `data/amp_sequence.xml` (new) | `AMP-UG-%(year)s-` padded to 5, starting at **731** so a fresh demo issues the references the deck and the mock already show |
| `views/amp_record_view.xml` (new) | The list (four columns), the record (commitment, *Where this money has gone*, the programme tab), the search view, the action |
| `views/menu.xml` | Menu **AMP** under the PBMS root, sequence 2 — directly after Programs, as the mock shows |
| `models/program.py` | `rpcms_amp_record_id` + related `rpcms_donor_name` / `rpcms_amp_commitment`; `rpcms_amount_delivered`; `_rpcms_amp_total` writing the budget from the commitment; the AMP record added to the Step 1 checklist; `_check_rpcms_amp`; **a UNIQUE index on `rpcms_amp_record_id`** |
| `models/rpcms_db.py` | `programme_delivered(code)` — sums the registry ledger's `value_ugx` for that programme's households |
| `views/program_view.xml` | The *Funding* group (record, donor, commitment, and the warning when none is chosen); the programme amount read-only once a record is set; delivered added to *Budget*; AMP columns on the list |
| `security/ir.model.access.csv` | Three rows for the new model |

`refugee-registry/scripts/`: `demo_seed.py` seeds an AMP record per programme
(each programme has its own `donor`) and points the programme at it;
`reset_demo.py` removes every AMP record **after** the programmes — one funding
a programme refuses to be deleted, which is the point — and puts the reference
counter back to 731, so a reset really does leave a fresh system.

### Decisions worth knowing

- **The one-to-one rule is a UNIQUE index**, not a convention. `_check_rpcms_amp`
  raises the readable version first, naming the programme already spending the
  money, but the index is what cannot be routed around.
- **The budget is written in `create`/`write`, not only in the onchange.** A
  JSON-RPC caller — the demo seed, a script, a test — fires no onchange and would
  otherwise leave the programme's budget at zero, failing its own Step 1 check
  with no hint why.
- **`delivered` is attributed through the household.** The shared ledger is the
  *national* record of assistance and carries no programme code; a household
  belongs to one programme at a time, which is what makes the join safe.
- **Assigned, delivered and paid are three different things**, and the record
  says each in its own sentence because they move independently — a partner can
  record a handover before PBMS has assigned anything. RPCMS still never pays.
- **No ledger rows were seeded.** Nothing else in this system writes the ledger,
  and inventing handovers to make a screen look busy would teach a flow that
  does not exist. *Delivered* is therefore 0 on a seeded system, and the record
  says so in words instead of showing a bare zero.
- **A percentage field was removed** after it came back over JSON-RPC as
  `3.3000000000000003` — Odoo's `float_round` artefact (`33 * 0.1`). The
  `usage_note` already states the percentage.

### Verified

Rebuilt the Odoo image and upgraded the addon (`./run.sh pbms`), then drove the
section over JSON-RPC:

```
AMP-UG-2026-00731 | West Nile Resilience Fund | 1,200,000,000 | committed | available
REFUSED commitment 0                     The commitment must be more than zero.
REFUSED a second programme on one record That AMP record is already funding another programme.
REFUSED a draft record                   AMP-UG-2026-00735 is draft. Only a committed AMP record can fund a programme.
REFUSED budget > commitment              ... is more than AMP-UG-2026-00731 commits ...
REFUSED deleting a record in use         ... is funding PRG-AMP-TEST and cannot be deleted.
REFUSED closing a record in use          ... Take the programme off this record first.
REFUSED Link partner (no AMP record)     Step 1 — complete the programme: AMP record (Funding) ...
budget followed the commitment           1,200,000,000 → 900,000,000 on the programme
```

`./run.sh demo-seed` then built the demo from scratch with AMP in place:
`AMP record AMP-UG-2026-00731 created for West Nile Resilience Fund` →
`programme PRG-2026-001 created in PBMS` → two partners linked → eligibility
approved 5 of 8 → cycle 2026-11 with UGX 750,000 assigned. The record reads
back: assigned 750,000, delivered 0, uncommitted 4,250,000.

`programme_delivered` was proved with three probe rows inserted straight into
the registry ledger: two CASH_FOR_FOOD rows for `PRG-2026-001` households and
one SHELTER_SUPPORT row for a `PRG-2026-002` household. Each landed on the right
AMP record (300,000 and 300,000) — attribution through the household works. The
probe rows were deleted afterwards (`delete ... where created_by='amp-probe'`).

All four views load (`get_view`, which validates the arch and its modifiers).
`./run.sh test`: **252 passed, 6 skipped** — one new test, that every demo
programme carries its own donor, plus `donor` added to the completeness check.

**Not verified by me:** the screens were not clicked through in a logged-in
browser. Posting credentials to Keycloak is blocked in this sandbox, as it was
for the assignment screens. Everything above went through JSON-RPC, which is the
same server-side path the browser uses, but the rendering itself is unseen.

Docs: kt/06 §3.3 (three new rows), kt/07 (**Trace 0** — recording a commitment;
**Trace H** — what a programme has delivered; Trace A gained the budget note),
HANDOVER §5 and §"Not built", the demo guide (step 0 in the flow table, the new
*The AMP record* section, the diagram and the reset list), and the mock page's
banner.

## 25 November 2026 — registry UI pass; MoU, ID expiry and ID renewal paused

### How it was done

The client allowed a headless login (`admin`/`admin`, Playwright driving the
system Chrome from a scratch venv). Every screen in the flow was screenshotted —
22 of them, card and list views, both records, the intake form, every menu,
both assignment screens, and a CSV import run end to end with a deliberately
messy file — and ranked by what a stakeholder notices first, each finding tagged
*overlay*, *metadata*, *extension* or *upstream* by what fixing it costs. The
client approved everything that does not replace an upstream file, plus four
changes of their own.

### The client's four changes

- **The household's ID field stays labelled "ID"** — the stakeholders asked for
  it. Only its placeholder changed: `UGA-00600001` was a real spare demo ID and
  read as a value already filled in; it is now `UGA-________`.
- **The MoU is out of the flow** — RPCMS cannot hold a signed MoU. The section is
  in `PAUSED_SECTIONS` (kept verbatim) and in `RETIRED_SECTIONS`, so the seed
  deletes it from the form and the record. The partner gate is switched by
  `MOU_REQUIRED = False` in the registry's `domain_services.py` **and** in PBMS's
  `rpcms_db.py` — they must agree, or PBMS would link a partner the registry then
  refuses for every household. PBMS's Partners-tab MoU columns are commented out;
  its wording no longer mentions an MoU; `demo_seed.py` stops signing
  (`SIGN_MOU = False`).
- **The ID expiry date is off every screen and the import.** The widget is
  commented out; because the import reads its fields from the form, the column
  disappeared from the mapping screen and the template with no other change. A
  file that still has the column is accepted and the column is listed as *not
  used*. The submit payload line and the seed line are commented out beside it.
  The column and model field stay.
- **The ID renewal flow is paused.** It never had a screen or a trigger in the
  flow — it is a child-table register, a model and a domain service. They are
  marked PAUSED and left registered: deleting the definition row would have
  meant deleting metadata from a live database and breaking the by-name
  contract, for a register nobody can see.

### What changed on the platform's screens (metadata only)

- Household list: the ID appeared four times per row (record name, reference,
  and two configured columns). The configured columns are now *size,
  settlement, zone, programme, partner* — the ID shows twice, which is the
  platform's own card layout.
- Partner record: *URSB / NGO Bureau check passed* read **True**. They are now
  read-only selects with `true → Yes`, because the platform's boolean widget
  prints the raw value while a read-only select looks it up by `String(value)`.
- Partner record: the `PRT-` reference is shown (Organisation section). It is
  server-owned at intake (`PARTNER_SERVER_OWNED`) and on change requests
  (`PARTNER_CR_SERVER_OWNED`), because the form's `setdefault` would otherwise
  have let a blank posted back by the read-only box win.
- Household: **the Programme section is VIEW_ONLY with both fields read-only** —
  on the record, not on the form. Programme and partner are set only on the
  Assign households screens, which check the partner and the target area; a
  second, editable path on the form skipped both.

### What changed on our screens and in the extension

- **The column matcher.** It matched the field's own name or label only, so a
  typical partner file (`ProGres No, Location, Full name, Gender, Age,
  Relation`) got 1 of 6 suggested while the screen said "a suggestion is
  ready". It now scores every field × column: own name/label, then `SYNONYMS`
  (what partners call each field), then shared words; surest pairs first, one
  column per field, nothing below the threshold. Four realistic header sets map
  6 of 6; unrelated columns (*Phone*, *Remarks*) stay unmapped.
- **Next-step messages** named CLI commands ("Run submit"); they now name the
  screen's buttons.
- **Batch page**: states in words; the button for the next step is the filled
  one (it used to be the disabled ProGres button); four tiles plus the others
  only when non-zero; the mapper folds to one line once applied; locations by
  name with the code under it (new `location_name` in the households API); the
  reason column wraps — the platform's `DataTable` makes every cell
  `whitespace-nowrap`, which pushed it off the page.
- **Import list**: a four-step strip instead of a 70-word paragraph; a real empty
  state.
- **Assignment screens**: breadcrumb and header link on one line; "1 child" not
  "1 children"; a shared `Select` (a real `<select>` drawn like the platform's
  fields); the Assign bar is sticky.
- **Both menus**: the *Import from verifiable credentials* group is left out
  while no credential is configured — it was a permanent "No options
  available". This is inside the two upstream files the overlay already
  replaces, so no new upstream file.

### Verified

Rebuilt the registry images and recreated the containers, `./run.sh seed`,
`./run.sh pbms`, `./run.sh ui` (the Next build includes the type check). Then
logged in and re-shot every screen: the form is ID / location / members; the
MoU section is gone from the partner record; an assigned household shows
*PRG-2026-001 — Bidibidi Cash for Food 2026* and *West Nile Relief Partners*
read-only, with no Edit link; both menus have no dead group. The same messy CSV
was uploaded again: **all six fields suggested**, *Expiry* listed as not used,
checks and ProGres run, the batch page showing *ProGres checked*, *Press Register
for approval*, and *Register for approval* filled. Not submitted; the batch and
its remembered mapping were deleted afterwards, as was the first audit batch.
PBMS's Link partner dialog no longer cites the MoU: Nile Hope reads only *not
validated by OPM (pending)*.

`./run.sh test`: **262 passed, 6 skipped** (+11: the matcher on real-world
headers and on unrelated columns, the MoU paused-not-deleted, the expiry off
every form/list/filter and the import, Programme view-only, the partner
reference server-owned, the ID label, Yes/No; three tests rewritten for the new
behaviour).

**Not done — each needs an upstream file replaced, which the client has not
approved:** navigation (Import and Assign are reachable only from a register's
⋯ menu; the home page links to neither), the grey photo box and card-view
default on the register list, blank labels for unassigned households in card
view, US-format date inputs, and the ~100 `MISSING_MESSAGE` console errors per
record page (the platform runs data values through translation).

Docs: demo guide (flow diagram and table, the demo script, a *Paused, not
deleted* table), HANDOVER §5, kt/01, 03, 04, 07, 09, 10, 11, `ui/README.md`.

### Later the same day — navigation (approved)

The one audit finding left for approval, because it needs an upstream file
replaced: the staff UI had **no navigation**, so Import and Assign were reachable
only from a register's ⋯ menu and the home page linked to neither.

The header now carries *Households · Partners · Import · Assign ▾ · Approvals ▾*
on every page, with the current section highlighted and the same list behind a
single *Menu* button on narrow screens. The links are a **new** file,
`ui/src/components/layout/RpcmsNav.tsx`; the replaced upstream file is
`Header.tsx`, which differs from `1c042e2` only by the import, one class on the
logo link (it no longer takes `flex-1`) and `<RpcmsNav />`. The links sit inside
the existing 70px row on purpose: a second row would also have meant replacing
`app/[locale]/layout.tsx`, which holds the padding that clears the header. So
the overlay now replaces **three** upstream files, not four.

Verified logged in: each link lands where it says (*Households* →
`/register/refugeehousehold`, *Partners* → `/register/ngopartner`, *Import* →
`/rpcms-import`, *Assign › To a programme* → `/rpcms-assign/programme`,
*Approvals › Changes to records* → `/tasks/change-request`); the current section
is highlighted on each; the dropdowns open and close; at 820px wide the *Menu*
button shows the whole list; no page errors. The Next build (with its type
check) passed.

Docs: `ui/README.md` (three replaced files, and why one row), kt/09 §3.1 and the
overlay file table, HANDOVER §5.

### Later the same day — a partner was given a household outside its area (fixed)

**Reported by the client.** They registered a partner, *Palabek Relief
Initiative* (`PRT-644890`, South Western), and a household of their own, then
on *Assign → To a partner* gave that partner two households — theirs, and one
in West Nile. Both went through. That should not be possible.

**Cause.** Choosing a partner only *pre-filled* the location filter with its
area; the filter stayed editable ("a partner may be asked to take a
neighbouring zone"), and nothing on the server compared a household's location
with the partner's. The programme screen already checked its target area per
household; the partner screen checked nothing.

**Fix — the same rule as the programme's target area, on the server.**
`assignment/service.py`: `_partner_area(ref)` reads where the partner operates
(refusing a partner with none recorded); `_inside(household, codes)` is the one
test for both rules — the household's own chain contains the place, i.e. it is
recorded **at that place or below it**. Not above: a household recorded only as
"Yumbe" is not known to be inside a Bidibidi partner. `_write` now takes a list
of `areas`, each with its own reason, and skips a household outside any of
them, by name, while the rest go through. `assign_partner` checks the partner's
area; `assign_programme` checks the programme's target area **and** the
partner's area, because a household assigned before today may be outside it.
`households(serving_partner=…)` keeps only what that partner may take and
returns `outside_partner_area` and `partner_area`, so the screen can say what it
left out instead of rows silently vanishing.

**Screens.** The partner screen, once a partner is chosen: only households
inside its area; the location filter limited to that area and the places in it
("Anywhere in … Base Camp"); a line saying how many waiting households lie
outside it; the "coarse households are shown too" note hidden, since there it is
no longer true; an empty-list message that says why. The programme screen: an
amber line when the partner holds households outside its own area.

**Verified live.** `./run.sh assign to-partner PRT-644890 UGA-00500023` (a
Yumbe household): *0 assigned — outside Palabek Relief Initiative's operating
area (South Western › Isingiro › Nakivale › Base Camp)*; the row was unchanged.
Logged in: choosing Palabek lists nothing and says *9 more waiting households
are recorded outside it*; the location filter offers only Base Camp; choosing
Bidibidi Youth Empowerment lists its 8. The programme screen for Palabek shows
*2 household(s) assigned … are recorded outside its operating area*.

**The demo seed broke the same rule.** West Nile Relief Partners (`PRT-412900`)
was registered for **Adjumani** yet registers the Bidibidi (Yumbe) households
of PRG-2026-001. It is now a West Nile **regional** partner (`UG-WN`) in
`mocks/data/ngo_partners.json`. Two new tests in `test_demo_data_files.py` hold
the seed to the rule: every seeded household is inside its partner's area, and
every unassigned one is inside some ready partner's area. They read the Master
Data seed, so `run.sh test` now mounts `seed/` read-only. The demo guide's
assignment walkthrough is rewritten with the new numbers (5 to `PRT-812045`, 5 to
`PRT-412900`, 3 of those under PRG-2026-001 with the two Yumbe-only refused;
PBMS 8 → 16).

`./run.sh test`: **269 passed, 6 skipped** (+7).

**Not changed — the client's data, pending their answer:**
* `PRT-644890` already holds `UGA-00600014` (Nakivale › **Juru**) and
  `UGA-00500024` (West Nile › Yumbe). Both are outside its recorded area,
  which is the **zone** Nakivale › Base Camp — so the client's own household,
  in a different zone of the same settlement, is outside it too.
* The running registry still has `PRT-412900` at Adjumani; the corrected area
  reaches it on the next `reset-demo` + `demo-seed`, or by updating that row.

## 25 November 2026 — approving a CSV import, without leaving the import screen

**Reported by the client.** They imported five households from a CSV, ran the
ProGres pass, submitted, then opened *Assign → To a partner* and found nothing
there. The households were all sitting in *pending verification*; approving them
by hand in Tasks worked and showed all five, but "it will become a manual work".

**Not a bug — a missing step, and a screen that did not say so.** A submitted
household is an intake submission, not a register row. It only becomes one when
OPM approves it, which is exactly right and is what makes a bulk import a faster
way to type rather than a side door. But nothing on the import screen said the
work was unfinished: the next-step line said "waiting for approval … once
approved, assign them", and the officer, who had just read every row's checks
and ProGres answer on that screen, then had to find the same five submissions
one at a time in Tasks. For five that is tedious; for five hundred nobody would
do it, and the households would never reach the register.

**The gate stays; the walk goes.** `POST /batches/{id}/approve` approves the
batch's submissions through the platform's **own** approval service
(`G2PAweProxyControllerService.list_tasks_for_request` → `submit_task_decision`,
artifact type `registry.intake_form`), with the caller's own bearer token. So
every validation the Tasks screen runs still runs, AWE records who approved and
when, and the comment says *"Approved from the CSV import screen"*. A caller AWE
does not accept as an approver is refused by AWE, exactly as in Tasks.

- **No service-token fallback**, unlike submit: submitting asks for a decision,
  approving *is* the decision and AWE records a name against it. `./run.sh
  import approve` therefore refuses with a message pointing at the staff UI.
- **The counts are derived, never mirrored.** `awaiting_approval` / `approved` /
  `rejected` on the summary and `approval_status` on each household row are read
  from `g2p_intake_form_submissions` on every request, so a submission approved
  from the Tasks queue shows on the import screen too. Mirroring it onto the
  batch row would have been a second truth that drifts the first time someone
  uses the other screen.
- **One at a time with a Stop**, like the ProGres and submit passes.
- The register row appears a moment after the decision, when AWE calls the
  registry back — the screen is not lying when it briefly shows approved rows
  that the register does not have yet.

**Screens.** A third button, *Approve and register (N)*, filled when it is the
next thing to do. Two tiles, *Waiting for approval* (with the hint "Not in the
register yet, so the assignment screens cannot see them") and *Approved · in the
register*, shown as soon as anything is submitted rather than only when
non-zero. Each household row's Status column shows its approval state once
submitted, because before that every row just said SUBMITTED. The link to the
assignment screens now appears only when something is actually **approved** —
previously it appeared as soon as anything was submitted, which sent an officer
to a screen that could not show their households. A batch with a failed
submission is kept on the submit step: approving four of five would read as
finishing the file.

**Verified on the client's own stuck batch** (`a72cd98d…`, five households, all
PENDING). Before: *"5 households submitted and waiting for approval. Press
Approve and register"*, five rows *Waiting for approval*, tiles 5 / 0. Pressed
it; after: five rows *Approved · in the register*, tiles 0 / 5, next step *"5
households approved and in the register. Assign them to a partner"*. The five
register rows exist, `./run.sh assign overview` shows *5 with no partner yet*
(was 0), and the assign screen lists all five. AWE holds five decisions,
`approve` by *OPM Registry Administrator*, comment *"Approved from the CSV
import screen"*. `./run.sh import approve` refused with the expected message.

`./run.sh test`: **274 passed, 6 skipped** (+6 on the next-step wording).

Docs: demo guide (the import walkthrough, the CLI list, the HTTP routes), kt/04
§10, kt/05 Trace F (new stage 5 and the note), kt/11, HANDOVER §5.

## 25 November 2026 (later) — currency, partner naming, linking and unlinking

Four changes the client asked for, plus one bug they found.

### 1. The currency is configured, not compiled in

Every amount said UGX, written into field labels and into the sentences the
programme page builds. The same build run for another country would have
labelled that country's money UGX.

Now: `ir.config_parameter` **`rpcms.currency_code`** (default UGX) in PBMS, and
**`RPCMS_CURRENCY_CODE`** for the registry's generated form labels.
`models/currency.py` holds `currency_code(env)`, `money(env, amount)` and the
`rpcms.money.fields` mixin.

**A trap worth recording.** The obvious fix — keep "(UGX)" in labels as a
`{currency}` placeholder and rewrite it in a mixin's `fields_get` — does not
work for a model extended with `_inherit`: the extended model comes first in
the MRO, so the mixin's `fields_get` never runs and every label keeps the
placeholder. Two further things were learnt on the way: a list `_inherit`
**requires** `_name` beside it, or the extension silently becomes a new model
(the first attempt broke `g2p.program.definition` so thoroughly that the AMP
record could not find its inverse); and `fields_get` is not what the web client
reads for labels anyway.

So labels carry no currency at all — "Commitment", not "Commitment (UGX)" —
and the currency appears where it is actually needed: in every sentence through
`money()`, and once per group of amounts as the read-only `rpcms_currency`
field. Verified live by flipping the parameter to KES and back: the budget note
re-reads *"KES 150,000 of KES 1,200,000,000 assigned"* with no restart.

### 2. "NGO Partner" is now "Partner"

Labels only: the register subject, the form description and the four
translation keys. The mnemonic `NGOPartner`, the table names and every `PRT-`
reference are identifiers and are untouched. Verified on `/en/register/ngopartner`
and its intake form: both read *Partners*.

### 3. The link dialog's status is generic, and its list is no longer stale

**The bug the client found:** the dialog showed three partners in its table but
only one in the dropdown; after a page refresh, two. Cause: `partner_ref` was a
`Selection` whose options were computed by a model method, and Odoo bakes a
selection's options into the form view the browser caches. A partner validated
after the dialog was first opened in that session did not appear until the whole
page was reloaded.

Rewritten as transient **lines**, rebuilt by `default_get` every time the dialog
opens — there is nothing to cache. Each row shows the partner, its reference,
where it operates (resolved to a readable place through PBMS's location mirror)
and a status of **Compliant**, **Not compliant** or **Already linked** —
replacing the red list of blocker reasons, which made a routine screen look like
something had gone wrong. The reasons stay on the partner's own record. Several
partners can now be linked in one go, and the link's own `create()` still
re-checks the registry, so a partner that stopped being compliant since the
dialog opened is still refused.

### 4. Unlinking a partner

`action_rpcms_unlink` on each row of the programme's *Partners* tab.
**Refused while that partner still serves households under that programme**
(`count_partner_programme_households`): those register rows carry the pair, and
removing the link underneath them would leave the registry pointing at a partner
the programme no longer has. The message says to move them on the assignment
screens first. A registry that cannot be reached refuses too, rather than
guessing.

The Partners tab had to stop being `readonly="1"` for the button to work; the
rows are still not editable (`create="false" delete="false" edit="false"`, every
field readonly).

**Verified live** on the client's own programme: *Bidibidi Youth Empowerment*
unlinked cleanly, *Palabek Relief Initiative* refused with *"still serves 1
household under PRG-026-001"*. The test unlink was then re-linked, so their data
is as it was.

`./run.sh test`: **274 passed, 6 skipped**.

### Still open — the partner's operating area

The client's sixth point (households recorded only as `UG-WN` cannot be given to
any partner, because partners must record an area down to zone level) is
**not implemented**: it is a design decision and was put to them first. The
recommendation: let the partner's area be recorded at **any** level rather than
making it optional, refuse a blank one on the server, and add a national root to
Master Data for a genuinely country-wide partner.

Docs: demo guide (three new sections), kt/06 (currency, the wizard, unlink).

## 25 November 2026 (later still) — the currency setting had no screen

**Reported:** *"I'm unable to change the currency, can you show me how do I do
that."*

Fair. The value was fine — `ir.config_parameter` `rpcms.currency_code` held
`UGX` and every screen read it — but the only way into `ir.config_parameter` in
Odoo is **Settings › Technical › System Parameters**, and Odoo hides that whole
menu unless **developer mode** is on. The setting was configurable and
unreachable at the same time. Telling the client to switch on developer mode to
change their own currency is not an answer; it is the bug restated.

### What was added

`wizards/settings_wizard.py` + `settings_wizard_view.xml`: a transient
`rpcms.settings` dialog with its own menu item at **PBMS › Master Data ›
RPCMS Settings**, beside RPCMS Locations. It reads the parameter in
`default_get` and writes it with `set_param`, so nothing else changes: a
deployment that sets the parameter through Helm or SQL is unaffected, and the
value a developer set by hand yesterday is the value the screen shows today.

Three things the form does beyond holding a text field:

* **Previews the typed code, not the saved one** — `UGX 1,200,000` becomes
  `KES 1,200,000` as it is typed. The preview deliberately does not go through
  `money()`, which reads the parameter as it currently stands and so would
  always show the old value.
* **Refuses a blank, and refuses a code with a space in it**, each with the
  reason. Beyond that it does not police the value: ISO 4217 is three letters,
  but a deployment may want a symbol or a local abbreviation, and refusing one
  would be this screen inventing a rule nobody asked for.
* **Says what changing it does not do.** An administrator switching UGX to KES
  will reasonably assume the figures convert. They do not — there is one
  currency per deployment and what is stored is already in it — so the form
  says so on screen rather than leaving it to be discovered. It also names
  `RPCMS_CURRENCY_CODE`, because the registry baking a different code into its
  labels is the one way to get this wrong.

### Also

`scripts/demo_seed.py` printed `UGX {total}` for the cycle line. It now reads
`rpcms_currency` off the cycle, so the seed cannot caption Kenyan figures as
Ugandan.

New test `test_the_currency_in_form_labels_comes_from_the_environment`
(`test_intake_form_fixes.py`): reloads the generator with
`RPCMS_CURRENCY_CODE=KES` and asserts no generated label still says UGX, then
reloads it back and asserts an unset environment still reads as Uganda.

**Verified live** over JSON-RPC and in the browser: the menu item sits under
Master Data; the dialog opens on the saved value; a blank and `KES X` are both
refused with their reason; saving `KES` made the programme read *"KES 150,000
of KES 1,200,000,000 assigned"*. **Set back to UGX**, so the client's data and
screens are as they were.

`./run.sh test`: **275 passed, 6 skipped**.

## 1 December 2026 — ready for GitHub, and proved from a fresh clone

**Asked:** make the project GitHub-ready, with a setup guide so a new developer
can clone it and run it.

**Added:** `README.md`, `docs/SETUP.md`, `setup.sh`, `patches/`, `.gitignore`,
`.gitattributes`, and a git repository rooted at the project folder. Nothing is
committed yet. `dev/` and `refs/` are ignored: `setup.sh` fetches them from
OpenG2P's GitHub at the pinned commits.

**How it was tested:** cloned into an empty folder, with every container, volume,
network, image and port renamed so it could not touch the live stack, then
`setup.sh`, `./run.sh`, `./run.sh ui` and `./run.sh demo-seed`. It found four
faults that only an empty machine shows. Each would have stopped, or misled, a
new developer:

1. **The platform checkout was not obtainable.** Its git origin was a folder on
   one laptop and it carried an uncommitted change (Keycloak on :8080). Now
   `setup.sh` fetches it and applies `patches/`.
2. **`./run.sh` stopped at the PBMS step.** A fresh Odoo gives `admin` no PBMS
   role, so the location sync was refused. `pbms_addon` now grants the same roles
   the live system has.
3. **`admin`/`admin` silently got no registry roles.** `keycloak_seed.py` needs
   `httpx`, which the system `python3` does not have, and the error was hidden.
   It now runs in the platform's own venv and a failure prints a warning.
4. **`demo-seed` crashed linking partners.** It still used the link dialog's old
   `partner_ref` field, replaced by a tick list on 25 November. Not seen before
   because an already-seeded system skips that step; `reset-demo --yes` followed
   by `demo-seed` would have hit it.

**Result, one uninterrupted pass from a new clone:** 4 partners, 24 households
(10 unassigned), 5 of 8 eligible, UGX 750,000 assigned; `admin`/`admin` logged in
through Keycloak and read the assignment screens' data. Registry tests 275 passed,
6 skipped; PBMS tests 41 passed. The test stack was removed and the live stack's
containers, volumes, images and row counts were unchanged.

**Not tested:** downloading every image on a machine with an empty Docker cache
(not enough free disk here), and Windows or macOS.

## 3 December 2026 — biometric authentication at distribution (eSignet)

**Asked:** after eligibility, show entitled households as *not authenticated*; a
button sends the officer to eSignet, the refugee is authenticated by fingerprint
or face against mock biometric data matching the ProGres data, and the
entitlement is then recorded as handed over. Configurable, as a plugin, so other
projects and other identity systems can reuse it.

**Feasibility, settled first.** eSignet can do biometric login (SBI devices, ACR
`mosip:idp:acr:biometrics`), but it does not match biometrics itself: an
authenticator plugin asks an identity system. For UNHCR that means BIMS, which
has no public API for third parties today. So: the **real eSignet 1.8.0** with
MOSIP's own mock plugin, pointed at **our own mock BIMS** that does real template
matching (MOSIP's mock identity system accepts any biometric), and a **mock SBI
scanner**. Swapping in UNHCR later is a plugin and URL change in eSignet only.

**Where:** PBMS, not the registry. The registry's upstream registrant
authentication is built for 730-day KYC re-verification and stores claims; a
handover needs a minutes-long proof on the cycle screen, and PBMS only reads the
registry.

**Built:**
* `rpcms-pbms/odoo/g2p_beneficiary_authentication/` — a generic addon: OIDC
  provider (private_key_jwt, PKCE, ACR, claims, subject claim, validity),
  authentication log, callback, and a mixin any model can inherit.
* `g2p_refugee_programme` — entitlement statuses Not authenticated /
  Authenticated / Authentication expired / Collected / Superseded,
  **Authenticate** and **Record handover** on each row, distribution counters
  on the cycle. A re-assignment never changes or supersedes a collected
  entitlement.
* `refugee-registry/docker-compose.esignet.yaml`, `./run.sh esignet`,
  `esignet-stop`, `esignet-check`; mocks `bims` and `sbi`;
  `mocks/data/bims_biometrics.json` (fictional, one per ProGres ID).
* `docs/kt/13-biometric-distribution-esignet.md`.

**Bugs found only by running it for real** (the unit tests could not see them):
uvicorn's default parser rejects the SBI verbs (`--http h11`); Starlette's CORS
`*` leaves the SBI verbs out; eSignet wants the masked CSRF token; eSignet signs
with PS256.

**How it was tested:** eSignet ran as its own compose project. PBMS was **not**
installed into the live database: the new image was built under another tag and
run against a throwaway database, attached to eSignet's network only, with the
registry DSNs pointed nowhere. Then, in a real headless Chrome: PBMS login →
Authenticate → eSignet page discovered the mock scanner → Scan and Verify →
Allow → back in PBMS as Authenticated (reference `BIMS-AUTH-…`) → Record
handover → Collected. Refused as they should be: a different person at the
scanner, an unknown person, the inactive ProGres record, and an officer typing
and scanning a different valid refugee (eSignet accepts; PBMS refuses the
mismatch). Tests: registry 293 passed, 6 skipped (18 new); PBMS static 41
passed; Odoo 32 passed (new).

**Not done:** the national assistance ledger is not written by a handover (open
decision: PBMS only reads the registry); the live PBMS has not been upgraded
(`./run.sh pbms`, then `./run.sh esignet`); proxy collection, offline
distribution and the real validity window are undecided.

## 3 December 2026 — AMP form, Funding dropdown, Link a partner (fixes on `main`)

**Asked:** (1) adding a donor on a new AMP record should not show funding,
only an AMP record opened after saving; (2) the programme's AMP dropdown showed
only the reference; (3) *Link partner* failed with "a mandatory field is not
set … Model: RPCMS partner to link … Field: Wizard (wizard_id)".

**Done** (`rpcms-pbms/odoo/g2p_refugee_programme/`):

* `views/amp_record_view.xml`: *Funding*, *Where this money has gone*, the
  *Programme* tab and *Open programme* are `invisible="not id"`.
* `models/amp_record.py`: the record reads "Donor · AMP-UG-2026-00731" and
  `_rec_names_search` finds it by either. `views/program_view.xml`: the Funding
  dropdown is `no_create` (its *Create "…"* made a record from the typed text
  and failed on the required donor).
* `wizards/link_partner_wizard_view.xml`, two bugs:
  * Odoo 17's `boolean_toggle` saves its record when clicked (`autosave`
    defaults to true). Here the record is an unsaved dialog row, so it was
    created on its own without `wizard_id`. Now `autosave: false`.
  * With that fixed, the save still dropped every read-only column (the client
    leaves them out), so a ticked row reached *Link partners* with no partner
    reference and `linkable=False`, and nothing could be linked. Now
    `force_save="1"` on them.
* **Found while testing, older:** `data/amp_sequence.xml` had no `noupdate`, so
  every module upgrade (`./run.sh pbms`) restarted the AMP counter at 731, and
  the next new record failed with "That AMP reference already exists". Now
  `noupdate="1"`; version 17.0.1.0.1 with `migrations/17.0.1.0.1/pre-migrate.py`
  sets the flag on existing installs (Odoo reads the flag stored on the XMLID,
  not the file); and `_next_reference()` skips references already in use, so a
  database whose counter was already reset recovers by itself.
* `tests/test_amp_and_link.py`: 8 tests.

**Verified** in a throwaway Odoo (image built from this tree, its own Postgres,
a fake registry table of two fictional partners; the live stack untouched):
8/8 Odoo tests, PBMS static 41 passed. Real headless Chrome: the new AMP form
has none of the funding parts and the saved one has them; the dropdown lists
"Donor · reference" and typing the donor finds it; one click ticks a partner,
the save carries the row with its reference, and *Link partners* proceeds (it
then stopped at the benefit check, which the throwaway could not satisfy
without Master Data). A second upgrade left the counter where it was.

**Then asked:** do not show, at step 5, partners that cannot serve the
programme's area. **Done:** the *Link a partner* dialog lists a partner only
if its operating area overlaps the programme's target area, i.e. one is at or
below the other (`program._rpcms_area_overlaps`; the area is the partner's
lowest recorded level, `rpcms_db.partner_area_code`, the same place the
registry's assignment screens use). A partner for all of West Nile is listed
for a Bidibidi programme, and so is one in a Bidibidi zone; one in South
Western, one with no area, or one whose area PBMS's location copy does not
know (Master Data not synced) is not. A note names those left out. Partners
already linked are always listed. The link's `create()` refuses a
non-overlapping partner too, so no other path gets one in. The demo seed's
partners all overlap their programmes (PRT-412900 is all of West Nile;
PRT-812045 is in Bidibidi). Tests: 12 in `test_amp_and_link.py`, passing in the
throwaway Odoo; the dialog checked in headless Chrome (2 of 4 fictional
partners listed, the other 2 named in the note).

## 8 December 2026 — a programme's share of an AMP record; every member's own ProGres ID (branch `develop`)

**Asked** (three changes; the third, assigning households to a programme
rather than a partner, is **on hold** pending a discussion with a senior):

1. The programme screen should not show the donor's whole amount, but how much
   of it is committed to this programme, and use that amount.
2. Take each member's own ProGres ID (no ID, not registered); and in the CSV,
   map households with a household column holding any one member's ProGres ID,
   the same on each of its lines; the system then issues the household its own
   ID. Check each person with ProGres; count only registered members; the staff
   form gets a per-member ID too.

**Done — 1, PBMS** (`rpcms-pbms/odoo/g2p_refugee_programme/`, version
17.0.1.0.2):

* One AMP record may now fund **several programmes, each with its own share**.
  `rpcms_total_amount` is "Amount allocated to this programme", typed;
  `rpcms_amp_available` shows what the record would have left, live, red when
  over. `_check_rpcms_amp_share` keeps the shares within the commitment and
  names the other programmes; the commitment cannot be lowered below what is
  allocated. The Funding dropdown offers only committed records with money
  left (`is_available`).
* The record stores `programme_count`, `amount_allocated`, `amount_available`;
  its Programmes tab lists each programme's share. `amount_uncommitted`,
  `programme_id` and *Open programme* are gone.
* `migrations/17.0.1.0.2/post-migrate.py` drops the old UNIQUE index (Odoo does
  not drop a removed `_sql_constraints` entry) and recomputes `is_available`.
* Cycles warn against the programme's share, not the whole commitment.
* The *Link a partner* dialog no longer re-reads the registry when it is saved
  (`default_get` builds rows only when asked for `line_ids`).
* `result.py`: `household_ref` is labelled "Household", not "Household
  (ProGres ID)" — new households are `HH-…`.
* Tests: `tests/test_amp_shares.py` (7).

**Done — 2, registry** (`refugee-registry/`):

* `HouseholdMember` gains `individual_progres_id` and that person's
  `last_auth_outcome/_reference/_at`. On the form it is a required **ID**
  column of the members table, checked against the ProGres pattern.
* The intake hook (`intake_validation._verify_members`) authenticates **every
  member** and refuses the save on a NO or no connection, naming the person; a
  person already a member anywhere, or the ProGres ID of a household registered
  before this change, is refused. Members already answered YES with the same ID
  on the submission are not asked again.
* The household is issued **`HH-<year>-<number>`** (`household_ids.py`, Postgres
  sequence `rpcms_household_number_seq`), once per submission. Its `progres_id`
  is the **head's** ID, from the members list (written by the hook, and again by
  `recompute_composition` at ingest, with the head's ProGres answer). Both are
  server-owned. The **Identity** section is on the saved record only (Household
  ID, Head's ID, the answer); the form is Location, then Members.
* **Bulk import**: an import-only **Household** column (`household_key`,
  `fields.IMPORT_ONLY`) groups the lines; it must be one of its own people's
  IDs. A person with an empty ID cell is **left out** and their line says so
  (`SKIPPABLE`); a head with no ID refuses the household; one person on two
  households, or twice in one, is refused. The reference checks look at every
  person's ID. ProGres is asked **per person** (`_settle`): a NO for the head
  refuses the household, a NO for anyone else leaves them out, anyone
  unanswered keeps it waiting. Only included, authenticated people are
  submitted, and *Registered as* shows the issued HH- ID. Staging gained
  `head_progres_id`, `members_included`, and per-member
  `individual_progres_id`, `included`, `note`, `progres_*`. The import screens
  and `./run.sh import` show the household column, each person's ID and answer,
  and who was left out and why.
* **Demo data**: every seeded member has their own fictional ID
  (`UGA-0051<household><n>`, 76 added to the ProGres mock), and 40 more free
  spares (`UGA-00600021`–`060`). The demo seed issues HH- IDs and authenticates
  each person; it treats a household as present if its head's ID is on one, so
  it does not duplicate households seeded before. The sample files in
  `docs/demo_household_csv/` are in the new format; `data.csv` shows a household
  grouped by the spouse's ID and a child with no ID.
* Form metadata regenerated. Docs: HANDOVER, DEMO_GUIDE, KT 04/05/06/07/12.

**Verified:** registry suite 310 passed, 6 skipped (`./run.sh test`; new
`tests/test_member_ids.py`, plus import, domain and form tests). The new SQL
was run against real tables in a throwaway Postgres (submission → household
issued HH-2026-000003 and kept on re-save → members authenticated, head's ID
written back → not re-asked → pending and registered duplicates refused with
readable messages → ingest recount → the import's reference check), and the
demo seed's insert likewise (idempotent; a refused member left out). The UI
built (Next build with type-check) in a scratch image. Change 1: 19/19 Odoo
tests in a throwaway Odoo, upgraded from `main`'s module, plus headless Chrome;
PBMS static 41 passed. All throwaways removed; the live stack was not touched.

**Not done / to know:**

* To run it: `./run.sh` (rebuilds the registry images and the ProGres mock,
  whose ID list is baked into `refugee-mocks:local` — without the rebuild the
  new IDs answer NO — and upgrades the PBMS addon; the staff API adds the new
  columns and the sequence as it starts), then `./run.sh seed` for the form,
  `./run.sh ui` for the import screens, and `./run.sh demo-seed` if wanted.
* Households registered before keep their old reference (the head's ProGres
  ID) and have members without IDs. Editing such a household's members through
  a change request now asks for an ID for each of them.
* A member **added by a change request** is checked for having an ID but is not
  authenticated with ProGres: the hook runs on intake only.
* The assignment screens still list households by the head's ProGres ID.

---

## 2026-12-08 — Change 3: households are assigned to a programme; partners follow from the zone

**Asked:** assign households to a programme only. The partners serving a
household are the programme's linked partners **in its zone**, recalculated
rather than stored (3b). A programme may take households no partner serves yet,
shown as *"No partner serves this location yet"*; being inside its target area
is still required (3c). The partner-assignment screen goes, and the household's
partner field only records who registered it (3d). **The tweak:** partners and
households must both have the full four-level address (region › district ›
settlement › zone). A CSV row without one is an error shown on the import
screen. This is what settles the "wide area" problem. One zone may have several
partners.

**Done:**

* **Full address.** The new `register_domain/services/full_address.py`
  (`require_full_address`) is called by both domain services'
  `validate_domain_attributes`. That covers every intake section save, every
  change request and the submission, for households and partners alike. The
  messages say where the address stops: *"…stops at the settlement (Bidibidi).
  Give the full address, down to the zone: …"*. The bulk import's reference
  check refuses an empty location, an unknown one, and anything that is not a
  zone, naming its level and giving an example code. The geo widgets carry
  help text, and the form metadata was regenerated.
* **Registry assignment** (`assignment/service.py`, `controller.py`):
  * Removed: `assign_partner`, `/assign-partner` and `/partners/{ref}/programmes`.
  * New `GET /programmes`: target areas and linked partners.
  * `households` gains `for_programme`, `outside_target_area`,
    `serving_partners`, `address_complete`/`address_stops_at` and
    `household_ref`. The location filter now looks down only.
  * `assign_programme(programme_code, household_ids)` has no partner check.
    Each household is refused, with its reason, if its address stops above the
    zone or it is outside the target area.
  * The trail's `partner_ref` records who served the household at that moment.
* **Domain check:** `check_programme` no longer asks for a partner or checks it.
* **PBMS:**
  * `_rpcms_serving_by_zone()`.
  * *Served by* (`serving_partners`) on results and entitlements;
    *Registered by* is kept, hidden by default.
  * Unlinking a partner is **allowed**. Its notification says who still serves
    the households in that zone, or warns that nobody does.
  * `count_programme_households_at` replaces `count_partner_programme_households`.
* **UI:**
  * The partner page is deleted. The nav and the ⋯ menu point at the programme screen.
  * The programme screen: choose the programme, see its target area and
    partners, a *Served by* column (shared / nobody yet), a red note for an
    incomplete address, and a "waiting for a partner" line after assigning.
* **CLI** `./run.sh assign`: `overview`, `partners`, `locations`, `programmes`,
  `pool [--for --at --find --aged --any]`, `to-programme`, `history`.
* **Demo data:**
  * Every mock partner's operating area is a zone. PRT-412900 and PRT-812045
    share Bidibidi Zone 1; Nile Hope is Zone 2; Kiryandongo is Pagirinya Block A.
  * PRG-2026-002 starts with no partner.
  * The ten pool households are in Bidibidi zones.
  * `demo_seed.move_to_zone` upgrades the coarse partners and households the
    seeder made before.
* **Docs:** HANDOVER, DEMO_GUIDE (assignment walkthrough rewritten, flow
  table, live demo, troubleshooting, limitations), KT 00/02/03/04/05/06/07/08/09/10/11,
  `ui/README`, SETUP.

**Verified:**

* Registry suite: 342 passed, 6 skipped. New `tests/test_full_address.py`;
  `test_assignment.py` rewritten; zone tests in the import and demo-data tests.
* PBMS static tests: 41 passed.
* Odoo module tests: 22/22 in a throwaway Odoo with a clean install, including
  three new ones (served by the linked partners in the zone, a programme with no
  partner, unlinking allowed).
* The assignment SQL, run against real registry tables in a throwaway Postgres
  with PBMS stubbed. It confirmed:
  * a shared zone, a zone nobody serves yet, an address that stops early, and
    a household outside the target area;
  * the location filter and the trail.
* The demo seed's move-to-zone works and is idempotent.
* The UI built (Next build plus type-check) in a scratch image.
* All throwaways were removed, and the live stack was not touched. Nothing is committed.

**Not done / to know:**

* **To run it:** `./run.sh` (rebuilds the mocks and images, upgrades PBMS),
  then `./run.sh seed` (form metadata), `./run.sh ui`, and optionally
  `./run.sh demo-seed`.
* **Older records keep their coarse addresses.** Partners and households that
  stop above the zone are listed with *"address stops at …"*, serve nobody or
  cannot be assigned, until a change request gives the zone.
  `./run.sh demo-seed` moves the records it created itself; the rest need
  change requests.
* **The live PBMS link PRT-412900 → PRG-2026-002 stays.** It is in live data
  and the seed only ever adds links. It is harmless, because that partner works
  in Bidibidi Zone 1, not Adjumani; unlink it in PBMS for a clean demo.
* **One zone per partner.** A partner working in several zones is not modelled.
* **Shared zones are not split.** Every linked partner in the zone is shown as
  serving its households; the officer does not pick one.
* **`registered_by_partner` is not set for new households.** It is kept for
  older ones.
* **The eSignet branch (`abhay_develop`) will need adapting** to these files.

---

## 2026-12-08 — A household in several programmes, never the same benefit twice

**Asked:** a household was limited to one programme. It should be able to
receive, say, school support for its children and an elderly pension at the
same time, without ever being given the same benefit twice.

**Decided with the user:**

* **Double benefit** means the same benefit type with overlapping dates. It is
  refused if the household is already in another programme with the same
  `rpcms_benefit_type` whose dates overlap.
* **Members aged 60+** is a new count (`number_of_elderly_members`) and a PBMS
  rule field.
* **Leaving** is a withdrawal with a reason. The enrolment is ended and kept,
  never deleted.

**Built:**

* **Registry: enrolments.**
  * New table `g2p_rpcms_programme_enrolments`, one row per household per
    programme, `ACTIVE` or `WITHDRAWN`. A partial unique index allows one
    ACTIVE row per pair, so a household can be enrolled again after a
    withdrawal.
  * `household.programmes` is a read-only copy of the ACTIVE codes.
  * `programme_code` is superseded. The startup backfill copies it into an
    enrolment once, only where the pair has no enrolment of any status.
* **Registry: assignment service.**
  * `overlaps` and `benefit_clash`.
  * `_programme_terms` reads every refugee programme's benefit and dates from
    PBMS. If PBMS is down, enrolling is refused.
  * `_enrol`, and `withdraw_programme`, which requires a reason.
  * The pool gains `none` and `for_programme`, with the `already_enrolled` and
    `outside_target_area` counts. Each row carries `programmes` and `clash`.
  * New route `POST /withdraw-programme`.
* **Registry: domain services.**
  * `ELDERLY_AGE = 60`, counted in `recompute_composition`.
  * `check_enrolments_still_fit` refuses a change request that moves a
    household outside a running programme's target area.
* **PBMS.**
  * The adapter's `enrolled_in` hybrid property turns
    `[('enrolled_in','=',code)]` into an `EXISTS` on the enrolments table. The
    stock domain compiler is unchanged.
  * Scope and entitlement rules now use `enrolled_in`. Migration `17.0.1.0.3`
    rewrites the old `-SCOPE`/`-ENT` rules.
  * The `rpcms_db` household queries now go through enrolments.
    `programme_delivered` counts a ledger row only if it matches the
    programme's benefit type and falls within its dates.
  * New benefit type `ELDERLY_SUPPORT` (mapped to `CASH_DIGITAL`).
  * New rule field *Members aged 60+*.
* **UI.**
  * The assignment screen has two modes, *Enrol households* and
    *Enrolled · withdraw*. It shows the programme's benefit and dates, and has
    a checkbox for households in no programme yet.
  * Each row lists its programmes and shows a red note for a clash. The
    *People* column shows *N aged 60+*.
* **CLI.**
  * New commands: `enrolled CODE` and `withdraw CODE … --reason`.
  * `pool --none` replaces `--any`.
  * IDs may be ProGres IDs or `HH-` references.
* **Demo seed.**
  * `PRG-2026-003` (school support) and `PRG-2026-004` (elderly support), each
    holding some `PRG-2026-001` households too.
  * `PRG-2026-005` (Yumbe food), left empty to show the refusal.
  * The `ELDERLY_SUPPORT` code was added to `seed/master_data.sql`.
* **`reset_demo.py`** now clears the enrolments table too (it was missed at
  first), with a test.
* **Docs:**
  * HANDOVER (the assignment section and the seed state).
  * DEMO_GUIDE (CLI, SQL, scope, seed table, the walkthrough rewritten,
    troubleshooting, limitations).
  * KT 00/02/03/04/05/06/07/08/09/10/11/12.

**Verified:**

* Registry suite: 373 passed, 7 skipped. PBMS static: 45 passed, including
  the new `test_enrolled_in.py`.
* Odoo module tests: 22/22 on a clean install of 17.0.1.0.3. The migration
  rewrote a planted `programme_code` scope rule and left a hand-made rule alone.
* Throwaway Postgres, real tables (`enrolcheck.py`), all passing:
  * the backfill is idempotent;
  * a household can be enrolled in a second programme, and the same benefit
    twice is refused;
  * re-enrolling is refused;
  * a withdrawal keeps who, when and why, and the household can be enrolled
    again afterwards;
  * the database refuses a second ACTIVE row;
  * the `programmes` copy, the trail and the move check are correct.
* On the same tables:
  * `rpcms_db.programme_households`, the counts and `programme_delivered` are
    correct (delivered is split by benefit and dates);
  * the adapter's `enrolled_in` returns the right households for `==`, `!=`
    and `in_`.
* UI: the Next build and type-check pass in a scratch image.
* All throwaways were removed. The live stack was not touched. Nothing is
  committed.

**To run it:**

1. `./run.sh`: rebuilds and upgrades PBMS to 17.0.1.0.3. The registry backfills
   enrolments on start.
2. `./run.sh seed-master-data`: adds `ELDERLY_SUPPORT`.
3. `./run.sh seed`: form metadata.
4. `./run.sh ui`.
5. Optionally, `./run.sh demo-seed`.

**Not done / to know:**

* "Same benefit" is PBMS's benefit type. Two food programmes recorded under
  different types are not caught.
* The screen withdraws only from active programmes. For an ended programme,
  use the CLI or the API.
* The move check relies on the change request carrying `internal_record_id`.
* The eSignet branch will need adapting.

---

## 2026-12-09 — Start failure explained; register export download fixed

**`./run.sh` did not start (morning).** The PBMS celery image failed to build:
its `pip install` step, which downloads from PyPI, did not finish. Docker's
cache showed that step was never completed, and the same build passed on a
retry, so this was a network failure, not a code fault. The run had already
taken the registry containers down, and `set -e` ended it there, so nothing
RPCMS was left running. The PBMS build output went to `/dev/null`, so the
real error was never shown. Fixed in `run.sh` with `build_image`: each image
build is retried once, and if it fails twice the end of its log is printed.
Both build loops use it. After the retry, `./run.sh` completed (exit 0). PBMS
is at 17.0.1.0.3, all four scope rules read `enrolled_in`, and the
enrolments table exists. None of the 15 households had a programme, so the
backfill had nothing to copy.

**Export → Download failed.** The export itself worked: the queue held two
COMPLETED exports with 21 records. The download link the platform stores is
signed for `http://minio:9000/...`. The UI opens it with `window.open`, and a
browser cannot resolve `minio` (the port is not even published). The link
cannot be rewritten, because the signature covers the host. This is the
platform's own behaviour on this local stack.

Fixed in the UI overlay:

* It replaces `src/app/api/register/get-export-queue-records/route.ts` (the
  fourth replaced upstream file). The route rewrites each download link to
  `/api/rpcms-export-file/<export_id>`.
* It adds the new route `src/app/api/rpcms-export-file/[exportId]/route.ts`.
  It looks the real link up in the backend's list of the user's own exports,
  never trusting the browser, and streams the file from inside the network.

**Verified** through :3000 with an admin token:

* The list carries the same-origin links.
* XLSX: 200, a real Excel file of 24,306 bytes.
* ZIP_CSV: 200, 21 households and 75 members.
* An unknown export ID: 404, with a message in words.
* No login: 401.
* `./run.sh ui` built (type-check included) and is running.

Docs updated: `ui/README`, KT 09, HANDOVER, and a troubleshooting row in
DEMO_GUIDE. Nothing is committed.

---

## 2026-12-10 — CSV household column is a temporary label (HH-1, HH-2, …)

**Asked:** in the CSV, the officer should not have to write one member's
ProGres ID in the household column. A temporary label such as `HH-1` should do;
the system still issues the household's real ID when it is registered.

**What was in the way:** the household column was validated as a ProGres ID
(`UGA-` and eight digits, exactly 12 characters), and `_check_members`
required it to equal one of that household's own members' IDs. Nothing
downstream needed that. ProGres authentication, the duplicate check and the
submission all use each person's own ID, and the household is registered under
its head's ID from the members. The key is only used to group lines, to fill
the staging row and to show which household a line belongs to.

**Changed:**

* `bulk_import/fields.py`: the household column is a label. It is 1–40
  characters (letters, digits, `- _ . /`, single spaces), with a message that
  gives `HH-1, HH-2` as the example, and new help text.
* `bulk_import/contract.py`:
  * New `group_key` (trimmed, inner spaces collapsed, upper-cased), so `hh-1`
    and `HH-1` group together.
  * The "must name one of its own people" rule is removed.
  * The template's example rows now use `HH-1` and `HH-2`.
  * The column matcher also recognises `temp_id`, `household_label`, `hh_ref`
    and similar headers.
* `bulk_import/service.py`: the duplicate check no longer falls back to
  looking the key up as a person.
* The staging column keeps its name, `progres_id` (`create_migrate` never
  renames a column). Its comments were corrected, and so were the UI comments.
* A member's ProGres ID still works as the label, so old files import
  unchanged.
* Sample files: all nine now use `HH-1, HH-2, …`, numbered per file. That
  includes the user's half-edited Adjumani file and, on request, `data.csv` and
  `refugee_household_1/2.csv`. Nothing else in them changed: the Smith
  household's region-only address and `data.csv`'s child with no ID are
  deliberate and documented.

**Verified:**

* Registry suite: 377 passed, 7 skipped. One old test was retired and five
  were added: labels group, a label naming nobody is fine, case-insensitive
  grouping, an odd label refused in words, and the template shows `HH-1`/`HH-2`.
* Every sample file went through the real contract with auto column-matching:
  * all clean batches have 0 issues, with keys `HH-1…`;
  * the errors file shows only its column-stage case (HH-4, no location);
  * the three older member-ID files still have 0 issues.

**To run it:** `./run.sh` rebuilds the staff API. Batches already staged keep
their old keys. Nothing is committed.

---

## 2026-12-10 — One partner per zone, across all programmes

**Decision (OPM, through the user's manager):** only one partner may work in a
zone, whatever the benefit, so there is never a question of which partner
serves a household. It applies across all programmes, not per programme. If
that changes later (say, a different partner per benefit type in one zone),
the two places to change are `zone_holders` in the registry and `zone_rivals`
in PBMS.

**Who holds a zone:** an ACTIVE partner in the register that is not REJECTED.
A rejected partner can never operate.

**Changed:**

* Registry (`domain_services.py`):
  * New `zone_holders(zone)` and `require_own_zone(record)`.
  * The partner's `validate_domain_attributes` calls `require_own_zone` right
    after `require_full_address`. That covers every intake section save, the
    re-check before approval, and every change request.
  * The partner's own row is not counted as a rival (matched by
    `internal_record_id` or `functional_record_id`), so an edit that keeps the
    zone still passes. The refusal names the partner that holds the zone.
* PBMS:
  * `rpcms_db.zone_rivals(ref, partners)`.
  * `agency_link.create` refuses the link, naming the other partner.
  * The *Link partner* dialog has a new status, **Zone not its own** (shown
    red, cannot be ticked).
  * `program._rpcms_serving_by_zone` adds `CLASH_NOTE` when two linked
    partners are in one zone, instead of showing them as sharing it.
  * The *Served by* help text is now singular.
* UI (`HouseholdPicker.tsx`): *Shared by N* is replaced by a red note: *Two
  partners in one zone - only one may work here. Move one in the registry.*
* Demo data:
  * `PRT-812045` (Bidibidi Youth Empowerment) moves from Bidibidi Zone 1 to
    **Zone 5**, which holds `UGA-00500006`, enrolled in both `-001` and `-004`.
  * `demo_seed.py` will not load a partner into a zone someone else holds.
  * `demo_seed.py` moves a seeded `PRT-812045` that is still in Zone 1
    (`LEFT_SHARED_ZONE`). A partner an operator has moved is left alone.
  * No two partners in `ngo_partners.json` share a zone.
* Docs: HANDOVER, DEMO_GUIDE (the rule, the demo step 6 wording, limits), KT
  04/06/08/09/10/11, and the demo CSV README.

**Verified:**

* Registry suite: 384 passed, 7 skipped. New tests:
  * a taken zone is refused;
  * the partner's own row is not a rival;
  * a free zone, or a section without an address, passes;
  * the partner form runs the check;
  * no two demo partners share a zone;
  * the seed's move;
  * no seeded household has two partners;
  * the elderly programme's partner still serves someone.
* PBMS addon: 26 tests, 0 failed, run in a throwaway Odoo that was torn down
  afterwards. New tests:
  * linking is refused when the zone is shared;
  * a rejected partner holds no zone;
  * the dialog marks *Zone not its own*;
  * a clash is flagged, not shared.

**Live data, left for the user:** West Nile Relief Partners (`PRT-412900`) and
Nile Hope Uganda (`PRT-318742`) are both in Nakivale Base Camp
(`UG-SW-ISI-NKV-BASE`) and both linked to `PRG-026-001`. This predates the rule
and now shows as a clash. One of them has to be moved to another zone in the
registry (a change request), and unlinked if its new zone is outside the
programme's target area.

**Deployed and checked live** (`./run.sh`, exit 0):

* PBMS addon upgraded; the dialog offers *Zone not its own*.
* *Served by* for `PRG-026-001` reads "Nile Hope Uganda (PRT-318742), West
  Nile Relief Partners (PRT-412900) - two partners in one zone: move one in
  the registry".
* The registry's `require_own_zone`, run against the live database:
  * a new partner in Base Camp is refused, with both names;
  * a free zone (Bidibidi Z4) passes;
  * an address edit of either live partner that keeps Base Camp is refused
    until the other one leaves.
* The URSB mock serves `PRT-812045` at `UG-WN-YUM-BDB-Z5`.

## 2026-12-10 — Distribution per person: who receives it, verify, distribute, receipt

**Asked:** pull `main` into the eSignet branch (conflicts), then build the step
after assignment: work out from the programme which individuals the aid is
for (children only, adults…), verify that individual biometrically, mark it
distributed and give a receipt. Decisions (the user): a programme setting for
who receives it; the whole household for cash for food or shelter (the head
collects), a group otherwise with an amount per eligible person; one line per
eligible person; a child's share is collected and verified by an adult of the
household; named *Distribution / Distributed*; a printable PDF receipt from
PBMS; any distribution officer, on PBMS.

**Merge:** `origin/main` merged into `abhay_develop` without committing (the
user commits). Three conflicts, both sides kept: `docs/WORKLOG.md`,
`docs/kt/00-INDEX.md`, PBMS `tests/__init__.py`. Semantic break found and
fixed: the 3 Dec flow authenticated the household's `household_ref`, which is
`HH-2026-…` since 8 Dec, not a ProGres ID. Mock BIMS enrolled 50 people; it
now enrols all 319 in ProGres (`scripts/make_mock_biometrics.py`).

**Done:**

* Registry: `number_of_adult_members` (18+) on the household, counted from
  the members like the other counts, backfilled at start-up, shown in
  *Household Composition* (metadata regenerated). PBMS adapter model/schema
  carry it; it is also an eligibility-rule field.
* PBMS programme: *Who receives it* (`rpcms_recipient`): whole household /
  children / adults / female / male / 60+ / every member. For a group the
  entitlement rule gets PBMS's own **multiplier** (the household's count of
  that group), so the amount is per person. A rule on a group's count
  suggests the setting; it locks once anything was distributed. Budget note
  and over-commitment warning count people, not households, for a group.
* `models/distribution.py`: `g2p.refugee.household.member` (a copy of the
  members at assignment) and `g2p.refugee.distribution` (one line per person
  receiving a share, inheriting the eSignet mixin). Subject = the collector's
  own ProGres ID; for a minor the collector is an adult of the household
  (head by default, changeable; changing drops the verification). Mark
  distributed consumes the verification, numbers a receipt
  (`RCPT-<year>-000001`, noupdate sequence) and returns the A5 PDF
  (`report/distribution_receipt.xml`; reprints say COPY). Lines are built
  when entitlements are collected; an unchanged refresh keeps them (and any
  fresh verification); a household that received anything is never
  re-assigned.
* Screens: cycle → **Distribution** (the desk, grouped by household, filter
  *To distribute*), PBMS menu **Distribution**, entitlement shows "2 of 3".
* Tests: PBMS 75/75 (62 `g2p_refugee_programme`, 13 auth) in a throwaway,
  removed; registry 403 passed, 7 skipped. Receipt PDF rendered with
  wkhtmltopdf in the throwaway and checked by eye.

**Live (10 Dec):** `./run.sh` exit 0 (all five addons upgraded; adult counts
backfilled, e.g. HH-2026-000022: 6 = 2 children + 4 adults), `./run.sh
esignet` up. *Refresh entitlements* on PRG-026-001 / Cycle - 1 built 2 lines
(whole household: the heads, UGX 150,000 each). Through the real eSignet,
driven over HTTP as the browser would: wrong person at the scanner → eSignet
*auth_failed*; another person typing and scanning their own ID → PBMS refuses
("Authenticated as UGA-00700110, but this is UGA-00700107's entitlement");
the right person → line **Verified**, `BIMS-AUTH-…`, valid 30 min. **Mark
distributed was not run on live data** (it is final by design); it and the
receipt PDF were verified in the throwaway.

**Not done:** the assistance ledger is still not written by a distribution
(open decision, unchanged); ages are as registered; collection by someone
outside the household is not built.

## 2026-12-11 — `./run.sh esignet`: "eSignet did not come up"

**Asked:** `./run.sh esignet` failed twice with *eSignet did not come up*.

**Cause:** `refugee-esignet` was in a restart loop (25 restarts). The image's
start script unzips the HSM client (`client.zip`) into the container's own
filesystem. After the container had run once, every restart found the files,
`unzip` stopped at "replace client/libpkcs11-proxy.so.0.1?", read EOF, and the
script exited 1. `docker compose up -d` never replaces a container whose
configuration has not changed, so re-running `./run.sh esignet` could not get
out of it.

**Fixed:** `esignet_up` in `refugee-registry/run.sh` checks whether eSignet
answers first; if not, it force-recreates the `esignet` container (no deps;
the data is in `esignet_pgdata` / `esignet_keystore`). Verified: the loop
cleared, PBMS re-registered as the same client (`rpcms-pbms-Z-TaGoJe4ehn`),
a second run kept the healthy container, `./run.sh esignet-check` passed for
the right person and failed (`auth_failed`) for the wrong one. Trap added to
kt/13 and HANDOVER.

## 2026-12-11 — Empty columns dropped; Claude files ignored

**Asked:** why the tables have so many columns, and keep only the necessary
ones; list the tables each step writes; keep Claude's files out of git.

**Found:** most empty columns on a register come from the platform's
`G2PRegister` / `G2PGeo` base classes (`latitude`, `longitude`, `altitude`,
`plus_code`, `address_line_1/2`, `postal_code`, `country_code`,
`link_foundational_id`, `record_image_document_id`, `record_status_reason`).
They are in `refs/` and PBMS's adapters map them, so they stay. The rest were
ours and dead, every one of them empty in the live database (checked first):

- households, their history and intake-form twins: `programme_code`
  (superseded by enrolments, 8 Dec), `village` (Master Data has no village
  level), `id_expiry_date` (paused 25 Nov);
- `g2p_rpcms_import_batches`: `programme_code`, `registered_by_partner`,
  `mapped_by`, `mapped_at`; `g2p_rpcms_import_households`: `programme_code`,
  `registered_by_partner`, `id_expiry_date` (gone from the models since 24 Nov).

**Done (user approved the drop):**
- Removed from the registry models, schemas, import staging, geo derivation,
  form labels (metadata regenerated), the demo seed; the PBMS registry adapter
  (model and payload); and PBMS's read-only household screen
  (`g2p_registry_addon`). `demo_seed.py` now also sets `number_of_adult_members`.
- Removed two checks that read `programme_code` although the form no longer
  has it: `_check_programme_and_location` (intake hook) and the household's
  `validate_intake_submission` / `_programme_of`. `check_programme` stays: the
  Assign households screen and `check_enrolments_still_fit` use it.
- `app.py`: the startup copy of `programme_code` into enrolments now runs only
  while the column exists, then `_drop_retired_columns` drops `RETIRED_COLUMNS`
  (`DROP COLUMN IF EXISTS`), so an older database is aligned on its next start.
- `.gitignore`: `CLAUDE.md`, `CLAUDE.local.md`, `.claude/`; `CLAUDE.md` removed
  from the index (`git rm --cached`; the file stays on disk).
- Docs: kt/03 §2.6a (retired columns), kt/03 §2.2/§2.7, kt/04, kt/05, kt/12
  (inconsistency 12 removed).

**Verified:** registry tests 401 passed, 7 skipped (four tests of the removed
code deleted, two added); PBMS adapter tests 45 passed. `./run.sh` rebuilt and
restarted everything: the columns are gone (households 42 → 39 columns, import
batches 24 → 20, import households 21 → 18), 21 households and 13 enrolments
intact, all five PBMS addons upgraded, no errors in the registry or PBMS worker
logs, and the PBMS adapter reads all 21 households with its new model.

## 2026-12-11 — A hand-over can only be recorded by Mark distributed

**Found (review):** `distributed`, `receipt_number`, `amount` and the other
hand-over fields on `g2p.refugee.distribution` were `readonly` on screen only.
Odoo's `write()` checks access rights, not `readonly`, and distribution
officers have write access to the lines (to choose who collects a child's
share). So through the API anyone with that access could mark a share
distributed, or change its amount, without a biometric verification.

**Fixed:** `G2PRefugeeDistribution.write` refuses every field except
`collector_id` unless the write runs as sudo, which is how the addon's own code
writes (verification callback, Mark distributed, receipt reprints, rebuilding
lines). Test: `test_a_hand_over_cannot_be_written_directly`. Throwaway run: 76
tests, 0 failed. Live addon upgraded with `./run.sh pbms`.

**Not changed:** programme administrators can still `create` a line through the
API (they have full rights on the model, as on the rest of PBMS).

## 2026-12-16 — The mock scanner is now MOSIP MockMDS

**Changed:** our own mock scanner (`mocks/refugee_mocks/sbi.py`) is replaced
by MOSIP's MockMDS 1.2.0.1-B3 (SBI 0.9.5, MPL-2.0), vendored in
`refugee-registry/mocks/mock-mds/` and built from source. It encrypts each
capture for the BIMS certificate and signs it, like a real device, so the
mock BIMS now verifies the signature, decrypts the capture and compares the
biometric record.

- Synthetic biometrics: `mocks/refugee_mocks/biometric_samples.py` makes a
  finger, face and iris record (ISO/IEC 19794-4/-5/-6:2011, PNG inside) for
  each ProGres ID, deterministically from the ID. The image build writes one
  MockMDS profile per person and checks every record with MOSIP's
  `biometrics-util` decoders. The BIMS makes the expected record for the typed
  ID and compares bytes. Every picture is marked as a synthetic mock.
- Who is at the scanner: `http://localhost:18112/__mock__/scanner` (the BIMS
  switches the MockMDS profile). Port 4501 no longer has a page.
- MockMDS needed three changes to work with eSignet's login page (oidc-ui
  1.8.0): accept `bioSubType: null` for a face; accept `_` in the transaction
  ID (eSignet's IDs are base64url); device certification `L1` (the page hides
  L0 devices). Each one is marked `RPCMS PATCH` and listed in its README.
- Left out of the vendored copy: prebuilt jars, the Windows DLLs, MOSIP's
  sample packets and the stream images (one was a photograph of a real
  person).
- Removed: `sbi.py`, `mocks/data/bims_biometrics.json`,
  `scripts/make_mock_biometrics.py`. After adding ProGres IDs, `./run.sh
  esignet` rebuilds the scanner with them.
- `./run.sh esignet-check` takes `MODALITY=Finger|Face|Iris`.

**Verified:** `test_biometric_mocks.py` rewritten (31 tests); registry tests
414 passed, 7 skipped. Through the real eSignet: `esignet-check` passed for
finger, face and iris, and failed as expected for someone else at the scanner
("no match"), an unknown person and an inactive ProGres record. In a browser,
eSignet's login page found `MOSIP-SINGLE01`, and Scan and Verify reached the
consent page (the PBMS callback was not running). The image is 462 MB.

## 2026-12-17 — The scanner asks who is at it, in its own terminal

**Changed:** choosing who is "at the scanner" from a list of every ProGres ID
on a BIMS web page (`/__mock__/scanner`) is gone. The scanner now runs in a
terminal of its own, `./run.sh scanner`, and at every **Scan and Verify** it
asks there for the ProGres ID of the person at the scanner, like putting a
finger on a device. Enter alone is someone nobody enrolled; no answer within
~26 s (eSignet waits 30 s) is a capture timeout and the officer scans again.

- MockMDS **patch 3** (`mocks/mock-mds/src/.../rpcms/ScannerConsole.java`,
  called from `TestMockSBI.main` and the Auth capture): asks only when it has a
  terminal; MockMDS's log then goes to `/tmp/mock-mds.log` in the container.
  Without a terminal, or with `RPCMS_SCANNER_ASK=0`, it behaves as before (the
  profile set with `POST /admin/profile`).
- Compose: `mock-mds` is in the profile `scanner`, so `./run.sh esignet` builds
  it but does not start it (and removes a background one left from before).
- `./run.sh esignet-check` starts a private scanner that asks nothing
  (`rpcmstest-scanner-check`, no host port), sets who is at it through
  MockMDS's admin API, and removes it; it works while `./run.sh scanner` runs.
- BIMS: the scanner page, `/__mock__/presenting` and `MOCK_MDS_URL` removed.

**Verified:** registry tests passed (two scanner-page tests replaced by two
for the new behaviour). `./run.sh scanner` driven in a pseudo-terminal against
the real eSignet: finger with the right person OK; face with someone else and
iris with Enter refused (`auth_failed`); a typo is asked again and the right ID
then succeeds; no answer gives error 801 after 26 s; typing with no scan
pending only prints a hint; Ctrl+C removes the container. `esignet-check`
passed while the scanner terminal was running. In a browser on eSignet's real
login page: the wrong person typed in the terminal gave *Biometric
authentication failed*; the right one went through to the PBMS callback (BIMS
log: `UGA-00431145 YES match`).

## 2026-12-17 — reset-demo restarts household numbering

**Found (user):** after `./run.sh reset-demo --yes` and a CSV upload, the first
household was `HH-2026-000045`, not `HH-2026-000001`. The reset emptied every
household table but not the Postgres sequence the IDs come from
(`rpcms_household_number_seq`); PBMS's AMP counter was already reset.

**Fixed:** `scripts/reset_demo.py` resets the sequence after the registry wipe,
so the next household is `HH-<year>-000001`. If a household somehow survived,
numbering continues after the highest number still in use, so IDs stay unique.
The dry run shows the line ("next would be …; starts again at …000001").
Test: `test_reset_restarts_the_household_numbering_the_intake_hook_uses`.

**Verified:** registry tests 415 passed, 7 skipped. On a throwaway Postgres: the
counter at 44 with no households left gives 1; with `HH-2026-000007` left it
gives 8; with no sequence yet it does nothing. Dry run on the live stack shows
"next would be HH-<year>-000051; starts again at HH-<year>-000001" (nothing
changed).

## 2026-12-17 — Audit: change requests now do what intake does

Whole-flow audit after the reset-numbering bug. Everything below is in the
registry extension; PBMS and the eSignet addon needed no change.

**Fixed**

1. **Member changes never recounted the household (money).** A change request
   adding, removing or re-aging a member left `household_size` and
   `number_of_children/adults/elderly/female/male` as they were. PBMS multiplies
   per-person entitlements by those counts, while distribution splits the amount
   over the members actually listed, so three children's amount could be split
   between two. `G2PRegisterDomainServiceHouseholdMember.post_approve` now
   recounts (and takes the head's ProGres ID and answer onto the household).
   A change that would remove every member is refused.
2. **Members added or re-identified by change request were never checked.**
   No ProGres authentication, no check against other households. `pre_approve`
   now refuses an ID registered elsewhere or on an open submission, asks ProGres
   (refusing NO or unreachable, as intake does) and stamps the answer on the row.
   Client values for the answer and `household_progres_id` are dropped.
3. **A household or partner that moved kept its old region...zone.** The cache
   columns were only derived at intake. Partners' stale `operating_zones` kept
   holding the zone they left (one partner per zone) and PBMS read it to decide
   who serves whom. Both registers now re-derive on approval, and a change
   request can no longer type those columns, the household reference or the
   head's ProGres ID.
4. **Approved submissions held their IDs for ever.** The "already on a
   submission" check counted every APPROVED submission, and intake rows stay
   after ingestion, so a person removed from one household could never be
   registered again (intake and CSV import). Now only PENDING, or APPROVED but
   not yet ingested (`SUBMISSION_STILL_OPEN`).
5. **URSB / NGO Bureau unreachable meant REJECTED for good.** The partner was
   saved NON_COMPLIANT and approval then rejected it. Now nothing is saved and the
   clerk is told to try again, as for ProGres.
6. **`PRT-<last 6 URSB digits>` could clash** for two URSB numbers ending alike
   (SYS-ERR at approval). The reference grows by a digit until it is free;
   existing references are unchanged.

Tests: `refugee-extension/tests/test_change_request_hooks.py` (15). Registry
suite 430 passed, 7 skipped. The new SQL was run read-only against the live
registry schema.

**Not changed (ODK, reported only):** see the audit notes given in chat.

**Also (run.sh):** `./run.sh start` stopped printing the port list after the
merge from main. `odk start` runs just before `status`, and under `set -e` a
failing ODK step ended the script there. ODK is now non-fatal: the ports always
print, followed by a note to retry with `./run.sh odk`.

**Also (ODK setup, with the user's go-ahead):** the first `./run.sh odk` after a
stop failed with `POST /v1/sessions returned HTTP 502`. `setup_odk.py` waited
for Central's home page, which nginx serves at once, not for the API behind it,
which is still checking its database. It now waits for `/v1/users/current`
(401 = API up). Checked against the running Central.

## 2026-12-17 — The assistance ledger is retired; PBMS guards double-dipping

**Why.** One partner serves a zone and households are registered to zone
level, so two partners never serve one household. The shared cross-partner
ledger had nothing left to catch, and nothing in the flow wrote to it. Decision
C1 is superseded (docs/DECISIONS.md).

**Registry.**
* `AssistanceLedger` and `AssistanceReferral` leave the screens:
  `g2p_register_definitions.sql` no longer inserts them and ends with a
  `DELETE` of the two rows, so `./run.sh seed` removes them on an existing
  install. Their tables, ORM models, constraints and domain services are kept,
  dormant (no data dropped). Checked read-only on the live registry: both
  tables are empty and no other table refers to the two register ids; the new
  SQL was applied to a throwaway copy of the live table (six registers left,
  re-run is a no-op).
* `services/duplicate_check.py` (`DuplicateAssistanceCheckService`,
  `AssistanceReferralService`) is removed, with its tests. Register labels
  regenerated (`scripts/generate_register_metadata.py`).

**PBMS.**
* *Recorded as delivered* is the sum of the programme's own distribution lines
  marked *Distributed* (every cycle, closed ones too), not the ledger.
  `rpcms_db.programme_delivered` is gone; the AMP wording follows.
* The worker's `CrossPartnerDuplicateRule` and its ledger mapping are removed;
  eligibility is the plain `RegistryDB` one. `REGISTRY_ADAPTERS_DUPLICATE_*`
  are gone from `docker-compose.pbms.yaml`.
* **No overlapping cycles in one programme.** Creating a cycle, or moving its
  dates, over another cycle of the same programme is refused ("X overlaps Y
  (start to end): two cycles of one programme cannot cover the same days.").
  Closed cycles count; a cycle without an end covers its start day. Existing
  cycles are not re-checked until their dates are edited.
* **One share per person per cycle.** A member who already holds a line in
  another household this cycle — handed over, or in a household that has
  started distributing — gets no line when the entitlement is built; the
  others keep the same per-person share, and the entitlement list shows
  *Receives elsewhere*. **Mark distributed** refuses a second handover to one
  ProGres ID in one cycle, naming the other household and receipt.

Tests: PBMS Odoo 67 (was 55: +2 delivered, +6 cycle overlap, +4 one share),
PBMS pytest 31 + `test_no_ledger_reader.py`; registry 403 passed, 7 skipped
(the referral tests and the two registers' contract cases went with them).

**To put it on the running stack** (not done — it writes live data): rebuild
and restart PBMS (`./run.sh pbms`, which upgrades `g2p_refugee_programme` for
the new entitlement column and rebuilds the worker), then `./run.sh seed`.

**Applied to the running stack (same day, with the user's go-ahead).**
`./run.sh pbms` upgraded all five addons (`rpcms_elsewhere_note` column
present; the worker imports without the duplicate rule and has no
`REGISTRY_ADAPTERS_DUPLICATE_*`). `./run.sh seed` left six registers
(RefugeeHousehold, NGOPartner, SelfRelianceSurvey, IdRenewalRequest,
HouseholdMember, Score); the staff UI menu no longer shows the ledger or
referrals, and both dormant tables are still there (0 rows). In PBMS,
PRG-026-001 shows *Recorded as delivered* UGX 200,000 (its one distributed
share, RCPT-2026-000002), and so does its AMP record AMP-UG-2026-00731. A cycle
10 Jan–10 Feb over C-1 (17 Dec–17 Jan) was refused: "C-OVERLAP-TEST overlaps
C-1 (2026-12-17 to 2027-01-17): two cycles of one programme cannot cover the
same days." Nothing was created.

---

## 2026-12-18 — PBMS run the way play.openg2p.org runs it (branch `develop`)

**Asked:** the client's senior wants PBMS to look and work like OpenG2P's demo
(play.openg2p.org, used read-only as reference). Plan approved in chat; work on
`develop` after a fast-forward from `main`. Nothing committed; live stack untouched.

**Done**

| Part | What changed |
|---|---|
| Look | `muk_web_theme` (apps bar, #243742 / #5D8DA8); `pbms_theme_extension/style.css` keeps only the full-width form rule |
| Programme form | PBMS's own tabs (Eligibility Rules, Entitlement Rules, workflows) + our Funding, Refugee, Budget, Partners, read-only Household results; Run / Refresh / Approve, rule builder and Cycles & entitlements tab removed |
| Rules | `models/pbms_rules.py`: rule 1 (`-SCOPE`) locked, other rules narrow it (no UNION); one entitlement rule; amount = its quantity, who receives it = its multiplier; defaults created once, never overwritten |
| Results | ✓ / ✗ / ? per PBMS rule domain (`rpcms_db.domain_holds`, `explain_rule`); lists snapshot the PBMS rules |
| Cycles | Create New Cycle wizard takes a cycle end; status computed (Awaiting approval → Open for distribution → Closed); Close cycle; disbursement list approvable but envelope forced to `not_applicable` (never pays) |
| PBMS View screen | `hooks.rpcms_default_pbms_settings` fills `g2p_pbms.staff_portal_api_url` / `keymanager_sign_application_id` once if empty (the View screen errored without them); `g2p_registry_addon` 3.1.3 places the beneficiary search on View › Beneficiaries for refugee households |
| Seed | `demo_seed.py` follows the standard steps (enrolment cycle → list → approve; disbursement cycle 1–30 Nov 2026 → list → approve) |
| Migration | `17.0.1.0.5`: marks scope rules, narrows operators, recomputes cycle status, fills the two settings |
| Docs | kt/01, 03, 06, 07, 12, 13; registry README; HANDOVER; DEMO_GUIDE |

**Verified**

| Check | Result |
|---|---|
| PBMS addons (throwaway DB) | 129 / 129 (refugee programme, beneficiary authentication, registry addon) |
| `rpcms-pbms/test` | 31 passed, 2 skipped |
| Registry `./run.sh test` | 408 passed, 7 skipped |
| Throwaway stack (`rpcmstest-*`: own Postgres ×2, Redis, Odoo :28069, celery, staff API, mocks; registry + Master Data copied by `pg_dump`) | Seed: PRG-2026-001 5 of 8 eligible, Cycle 1 open for distribution, 5 entitlements, UGX 750,000; re-run idempotent; both lists `envelope_creation_status = not_applicable`, worker received no envelope task. UI: Enrolment Cycles › Create New Cycle › list (3 of 6) › View (Statistics, Beneficiaries) › Approvals › Approve. Torn down with `docker rm -fv` |

**Found on the way:** the Approvals queue shows a list only to users in its stage
group (*Enrolment Approval* / *Disbursement Approval*); live `admin` has them.

**Applied to the live stack (user's yes, same day):** `./run.sh pbms` (all five
addons upgraded; `g2p_refugee_programme` 17.0.1.0.5, `g2p_registry_addon`
3.1.3, `muk_web_theme` installed, the two View settings filled), then
`./run.sh reset-demo --yes` and `./run.sh demo-seed`. Before the reset the four
databases it touches (`refugee_registry`, `awe`, `pbms`, `pbms_bgtask`) were
saved with `pg_dump -Fc` to the session scratchpad. Result: PRG-2026-001 5 of 8
eligible, Cycle 1 (1–30 Nov 2026) open for distribution, 5 entitlements, UGX
750,000; both lists `not_applicable`; the View screen's beneficiary search
returns the 5 households.

**Fixed on the way:** `reset_demo.py` deleted each programme's eligibility rules
before the programme and stopped at the now-locked rule 1; it now deletes them
with `rpcms_internal` (test `test_reset_removes_the_locked_programme_rule_as_rpcms`,
RED → GREEN; registry suite 409 passed, 7 skipped).

### 2026-12-18 (later) — rules in plain words; benefit codes stay ours (branch `develop`)

Asked: should RPCMS use PBMS's benefit-code catalogue as play does? Decided
with the user: **no**. A benefit code says what a programme hands out and in
what unit; RPCMS hands out money from the AMP record, one amount per
programme, so RPCMS keeps making the one code itself and the *Program Benefit
Codes* tab is hidden on refugee programmes. Instead, the rules read the way
main's builder did:

| What | Done |
|---|---|
| Eligibility rule | *Household field / Comparison / Value / Effect* (Must match = INTERSECT, Leave out = EXCEPT). Name ("Household size at least 5"), PBMS domain and an **SQL query** preview written from them; mnemonic and set operator hidden. Older rules read back (`rpcms_backfill_conditions`, migration `17.0.1.0.6`) |
| Entitlement rule | *Amount* and *Who receives it*; multiplier, code, benefit code, registry, domain filled for the officer |
| Default rule 2 | `household_size >= 5`, "Household size at least 5" (was `> 4`, "Default rule: 5 or more members") |
| Household results | the figure shown under the field's label ("Household size is 3") |
| Demo seed | creates its rules by condition |

Our PBMS build has no domain editor or SQL view on the rule form (play runs a
newer PBMS), so both are ours. Individual registry: not started (user's call).

Verified: PBMS addons 144/144 (15 new in `test_plain_rules.py`), registry
410 passed / 7 skipped (new `test_seed_states_rules_as_an_officer_does`),
rpcms-pbms 31 passed / 2 skipped; forms checked in a throwaway PBMS (rule
dialog: name and SQL follow the condition live; entitlement dialog: Amount +
Who receives it), torn down.

**Applied to the live stack** (user asked, 18 Dec 2026): PBMS DB backed up
(`pg_dump`, temporary scratchpad), `./run.sh pbms` rc 0, module `17.0.1.0.6`.
The migration gave 5 rules a plain condition; their domains are unchanged, so
the seeded default reads "Household size greater than 4" (same rule as before;
a new programme's default is "at least 5"). Entitlement amounts unchanged.
Login 200.

### 2026-12-18 (later) — Distribution after Disbursement Cycles in the top menu

User asked. Top menu is now Approvals, Programs, AMP, Enrolment Cycles,
Disbursement Cycles, Distribution, Master Data (`views/menu.xml` gives every
top menu its own sequence, PBMS's included; ties had fallen back to creation
order). Test `test_menu_order.py` RED → GREEN; PBMS addons 145/145.
Applied to the live stack (user asked): `./run.sh pbms` rc 0, menu order confirmed
in the database, login 200.

## 2026-12-21 — The ODK survey mapping survives reset-demo

*(Made on `abhay_develop` as d7bfa5e; brought to `develop` on 22 Dec 2026, which had the same bug.)*

**Symptom.** An ODK PMT survey for HH-2026-000001 was accepted by the
registry (matched to the household) but never became a change request:
transformation failed five times with "Template document not found for
document_id c5cbcdb2-…".

**Cause.** The registry converts each survey with the mapping template
`poc/pmt/odk-household-update.json.j2`, stored as an uploaded document (a row
in `g2p_registry_documents`) that `incoming_templates` points at. reset-demo
emptied `g2p_registry_documents` (household uploads live there) but kept
`incoming_templates`, so after every reset the setting pointed at nothing.
`./run.sh odk` did not repair it: it only checked that the setting existed.

**Fix.**
- `scripts/reset_demo.py`: `KEEP_ROWS` keeps the documents that
  `incoming_templates` / `outgoing_templates` point at; the wipe, the dry-run
  count and the closing sweep all use the same filter (`delete_sql`,
  `count_sql`).
- `scripts/setup_odk.py`: `TEMPLATE_QUERY` counts the template only while its
  document row exists, so a missing file is uploaded again.
- `seed/odk_pmt.sql`: the `incoming_templates` insert now updates
  `template_document_id` on conflict, so the setting follows the new upload.

Tests: `refugee-extension/tests/test_odk_template_survives_reset.py` (6, run
the real SQL on SQLite; RED then GREEN); registry 414 passed, 7 skipped.

**Applied to the running stack (with the user's go-ahead).** `./run.sh odk`
uploaded the template again; `incoming_templates` now points at
`2bd1c2e4-…` (`odk-household-update.json.j2`, bucket `templates`). The
survey that failed before the repair stays FAILED (its five attempts were
used) and has to be submitted again in ODK.

Also seen: a second ODK project, "RPCMS Update RH" (form `rpcms_pmt_poc_1`),
was added by hand on 18 Dec. The connector only reads "RPCM PMT Demo" /
`rpcms_pmt_poc`, so submissions there never reach the registry.

**reset-demo clears ODK's submissions too (same day, on the user's request).**
`setup_odk.py submissions [--yes]` lists every submission still in ODK Central,
in every project and form, or moves them to Central's trash (Central's own
Delete, `DELETE /v1/projects/:id/forms/:form/submissions/:instanceId`,
restorable until Central purges it). `run.sh reset-demo` runs it on the host
after `reset_demo.py` (whose container cannot reach Central), with the same
flags; `--orphans` leaves ODK alone, and a stopped Central is left alone with a
note. The connector keeps its checkpoint, so nothing old is sent again.
Tests: `test_odk_reset_submissions.py` (10, against an in-memory Central; RED
then GREEN). Live dry run: "2 RPCM PMT Demo / rpcms_pmt_poc, 2 RPCMS Update RH
/ rpcms_pmt_poc_1 — 4 submission(s) would be moved"; `--orphans` printed no
ODK section; the registry part no longer counts the kept template document.
Not run with `--yes` on the live stack.

## 2026-12-22 — Three fixes from the client's review (on `develop`)

The user raised three problems; designs agreed in chat ("for first, 1 - B /
2 - yes / 3 - as well", then "yeah go ahead on develop"). Done in the order 3, 2, 1B.

**3. Who receives it, and how it is given.** *Symptom:* PRG-026-003 ran at
150,000 *for each child*, and a household with three children got 3 × 50,000.
*Cause:* PBMS's entitlement worker computes `min(amount × count,
max_quantity)`, and RPCMS set each programme benefit code's `max_quantity` to
the amount. *Fix* (`g2p_refugee_programme`, 17.0.1.0.7):
- no cap. `rpcms_uncap_benefit_codes()`, run by `migrations/17.0.1.0.7`.
- new **How it is given** (`rpcms_given`) beside *Who receives it* for a
  group. *To each of them*: multiplier = the count, one line per person.
  *Once per household*: no multiplier and a `(<count>, '>', 0)` leaf in the
  rule's domain, so one amount for a household with at least one of them, one
  line for the head.
- Nothing new is stored on the rule. Both choices are read back from the
  multiplier and the domain (`rpcms_db.entitlement_terms` /
  `read_entitlement_terms`), so existing rules read as *to each*.
- The programme stores `rpcms_given`. The budget note and the amount label
  follow it. The beneficiary list (`recipient_count_field`) and the
  distribution (`line_group`) use the same answer.
- Neither choice can change once the programme has distributed aid.

Tests: `test_recipient_modes.py` (12), plus a once-per-household case in
`test_distribution.py`. RED (ImportError) then GREEN.

**2. Benefit types screen.** New model `g2p.refugee.benefit.type`, menu
PBMS › Master Data › Benefit types (admins). It is an editable list.
- The code is made from the name and fixed once created.
- Delete is refused while a programme uses the type.
- Saved straight to Master Data's `g2p_attribute_values` (`ASSISTANCE_TYPE`),
  the list the programme dropdown and the registry's same-benefit check
  already read.
- Opening the menu syncs from Master Data first.

Tests: `test_benefit_types.py` (9). RED then GREEN. PBMS addons **166/166**.

**1B. Correct and resubmit a rejected partner.** AWE 1.2.2 has no "send back".
The registry extension gets the new `partner_correction/`:
`POST /rpcms-partner-correction/{submission_id}` (`intakeSubmission:edit`).
- It creates a new DRAFT on the partner form through the platform's intake
  service. It copies organisation, contacts, URSB and NGO Bureau numbers and
  the operating area, never `PARTNER_SERVER_OWNED`, and so the checks run
  again.
- It never finalizes the draft, and deletes it if a save fails.
- It records the link in the new table `g2p_rpcms_partner_corrections` (in
  reset-demo's list).
- An open correction is reused. An approved one ends it.

Staff UI: *Correct and resubmit* under the header of a rejected partner
registration. This replaces the fifth upstream file,
`IntakeFormSubmissionView.tsx`; the new files are `CorrectAndResubmit.tsx` and
the pass-through `api/rpcms-partner-correction/[submissionId]/route.ts`.
Tests: `test_partner_correction.py` (18), plus reset coverage. Registry
**445 passed, 7 skipped**; rpcms-pbms 31 passed, 2 skipped. UI: `tsc` clean on
the new files; ESLint finds only upstream's own 2 errors in the copied view,
the same as on the untouched original.

**Found: the staff UI image cannot be rebuilt from scratch.** `npm ci` fails
with a 404. The platform's `package.json` pins
`@openg2p/notification` to
`github.com/OpenG2P/notifications/raw/refs/heads/develop/client/openg2p-notification-0.1.0.tgz`,
which upstream has removed from every branch. Docker's cached `npm ci` layer
is gone here too. `refugee-registry-staff-ui:local` (12 days old) is the last
built image.

*Fixed the same day.* The user noticed upstream's new `version-history.yml`
workflow. Its comment says the client package is now a release asset
(`client-package.yml`). Upstream deleted
`client/openg2p-notification-0.1.0.tgz` from `develop` in `a97bb2f`
(17 Nov 2026). The last commit that has it is `01c678ab`, and that file's
sha512 is exactly the lockfile's `integrity`. The only release, `1.0.0`, is a
newer, different package (different sha512, version 1.0.0), so we did not
switch to it. `run.sh` `staff_ui` now rewrites that one URL in the BUILD
CONTEXT's `package.json` and `package-lock.json` to the `01c678ab` raw URL
(`NOTIFICATION_TGZ_GONE` / `NOTIFICATION_TGZ_PINNED`). The platform checkout
is not touched.

Nothing applied to the live stack, which was stopped.


**Applied to the live stack (22 Dec 2026, user: "yeah go ahead and apply it on live").**
- The first `./run.sh start` stopped at the PBMS upgrade with "Expected
  singleton: g2p.benefit.codes(45, 46, 47)". `rpcms_uncap_benefit_codes()`
  wrote several programme benefit codes in one `write()`, and PBMS's
  `g2p.program.benefit.codes.write` reads `self.benefit_code_id`, so it takes
  one record at a time. The upgrade is one transaction, so nothing changed.
  The registry was down until the re-run.
- Fix: write the codes one at a time. New test
  `test_caps_on_several_programmes_are_removed_in_one_call`, RED (the same
  error) then GREEN. PBMS addons 167/167.
- Second `./run.sh start`: all five addons upgraded. `g2p_refugee_programme`
  is at 17.0.1.0.7. "cap removed from 3 refugee programme benefit code(s)":
  PRG-026-001 and PRG-026-003 (children, each) and PRG-206-002 (household) are
  now at max 0.
- Registry: `g2p_rpcms_partner_corrections` created (empty), and the route
  appears in the OpenAPI document.
- `./run.sh ui` built with the repinned package and started.
- Checked from outside: the UI bundle has the button and the route. API and
  UI route answer 401 without a session. PBMS has the *Master Data › Benefit
  types* menu and the `rpcms_given` views.
- Not clicked through: the staff sign-in is on `keycloak:8080`. Nothing was
  created on the live data.

### Merged main (dashboard + ODK polling), and a Correct-and-resubmit fix

- `main` merged into develop with `--no-commit`: the Superset dashboard
  (`./run.sh superset`, `refugee-registry/superset/`) and main's ODK polling
  fix (the connector's own Redis on 127.0.0.1:16379, 10-second polls). One
  conflict, at the end of `scripts/setup_odk.py`: kept develop's
  `submissions` action (reset-demo) with main's `start(postgres)` and hidden
  `--redis`. The dashboard's views were checked read-only against develop's
  databases: every table and column exists, and the settlement lookup keys
  match. Superset is not started on live yet.
- The first live click of *Correct and resubmit* said the partner form was
  "not configured". The service keyed the form's sections by
  `section_mnemonic` (`ngo_organisation`) but named them by `section_id`
  (`ngo_partner_organisation_section`). The unit tests' fake sections made
  the same mistake. Now the sections are keyed by id, and the tests build
  their sections from the seed file (RED with the live message, then GREEN;
  suite 446 passed). Nothing was written by the failed click. The staff API
  was rebuilt and restarted on live.
- The second click failed on the UNIQUE index of the partner reference: the
  rejected registration still held PRT-644899. The reference picker treated
  a closed registration's reference as free but left it there; any new
  registration with a rejected partner's URSB number failed the same way.
  Ruled with the user: a REJECTED registration gives its reference up (only
  that column is cleared), so the new one keeps "PRT + last six digits". A
  registered partner or any registration that isn't rejected still blocks
  it, and the reference grows as before. Tested with fakes and replayed on
  a throwaway Postgres with the live table definitions; suite 448 passed.
