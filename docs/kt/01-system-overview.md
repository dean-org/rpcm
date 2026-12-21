# 01 — System overview

## 1. What RPCMS is

**RPCMS** — Refugee Partnership Coordination & Monitoring System — for Uganda's
Office of the Prime Minister (OPM), Department of Refugees. Many NGOs give aid in
refugee settlements on separate spreadsheets; households get the same aid twice,
others get nothing, national reports are late. RPCMS puts partners, households,
programmes and assistance on one platform so that:

* only **validated, compliant partners with a current permit** can work on a
  programme (a signed MoU was also required until 25 Nov 2026; that check is
  paused, not deleted — `MOU_REQUIRED`);
* every refugee household is **authenticated against UNHCR ProGres v4** — yes/no
  only, no personal data copied;
* **eligibility and entitlements** are computed by rule, per programme and cycle;
* the same household cannot receive the same assistance twice in a cycle
  (the shared ledger — designed and enforced in the database, not yet written to
  by any screen; see 05 §What is not wired).

## 2. It is not a new application

RPCMS is **two real OpenG2P Gen 2 products, extended**:

| Product | Version | What RPCMS keeps there | How it is extended |
|---|---|---|---|
| **OpenG2P Registry** | platform `1.2.2-rc.700` | NGO partners, refugee households, household members, the assistance ledger and its siblings | A Python **extension package** (`refugee-registry/refugee-extension/`) the platform loads by name, plus SQL metadata that defines the registers and forms |
| **OpenG2P PBMS** (Programme & Beneficiary Management) | `4.0.0-rc.22` | Programmes, eligibility rules, enrolment and disbursement cycles, entitlements | Four **Odoo addons** and a **registry adapter** for PBMS's background worker, in our fork `rpcms-pbms/` |

Neither product's own code is edited. Upstream images are pulled at a pinned
version and our code is layered on top (02 §Images).

## 3. The client's rules — every design choice traces back to one of these

| # | Rule | Where it is enforced |
|---|---|---|
| R1 | **RPCMS records assistance. It never pays.** | `g2p_refugee_programme/models/beneficiary_list.py` `action_approve_stage` **refuses** to approve a refugee disbursement list (approval is what would trigger payment); and G2P Bridge is pointed at `http://bridge-disabled.invalid` in `docker-compose.pbms.yaml` as a second line |
| R2 | **ProGres v4 is authentication only** — yes/no, a reference, a time. No name, photo, date of birth or case history | `connectors/base.py` `ProgresAuthResult` has exactly those fields; `refugee_household.py` stores only `last_auth_outcome/_reference/_at` |
| R3 | **One shared assistance ledger**; duplicate = same household + assistance type + cycle | `UniqueConstraint` on `g2p_register_assistance_ledger` (`models/assistance_ledger.py`) |
| R4 | **Field work offline-capable; ProGres needs a connection** | `client_event_uuid` idempotency key on the ledger; ProGres unreachable ⇒ `UNAVAILABLE`, never a cached YES (`connectors/http.py`) |
| R5 | **Gen 2 is a new build** — reuse Gen 1 ideas, never its code | `docs/gen1-reuse-notes.md` |
| R6 | **`refs/` is read-only** | Convention. Upstream clones for reading only |
| R7 | **Pin exact versions** | `docs/PINS.md`; lockstep tests (11 §Pins) |
| R8 | **Fictional data only** | Mock data files; every seed is fictional |

## 4. The nine steps, and which system owns each

Each step happens in the product that owns it, on that product's own screens.

| Step | What | System | Screen | Code that runs | Table that changes |
|---|---|---|---|---|---|
| 1 | Create a programme | PBMS | Odoo :18069 › Programs | `g2p_refugee_programme/models/program.py` `create()` → `_rpcms_provision()` | `g2p_program_definition` (pbms) + Master Data attributes |
| 2 | Register an NGO partner | Registry | :3000 › NGO partner register › Create new submission › *Register an NGO partner* | `intake_validation.py` → URSB + NGO Bureau mocks | `g2p_intake_form_ngo_partners` |
| 3 | Validate the partner | Registry | :3000 › Tasks (approve) | AWE → webhook → celery ingest → `G2PRegisterDomainServiceNGOPartner.post_ingest` | `g2p_register_ngo_partners.validation_status` |
| 4 | Sign the MoU (demo) | Registry | :3000 › partner record › change request | `pre_approve` / `post_approve` in `domain_services.py` | `g2p_register_ngo_partners.mou_status` |
| 5 | Link the partner to the programme | PBMS | Odoo › programme › Link a partner | `link_partner_wizard.py` → gate in `agency_link.py` | `g2p_agency`, `g2p_agency_program_benefit_codes` (pbms) |
| 6 | Register households (+ members) | Registry | :3000 › Refugee household register › Create new submission › *Register a refugee household*, or › *Import from file* (CSV) | `intake_validation.py` (ProGres + programme check) / `bulk_import/` | `g2p_intake_form_refugee_households` → `g2p_register_refugee_households` |
| 7 | Enrolment list and approval | PBMS | Odoo › Enrolment Cycles › Create New Cycle › View; then Approvals (PBMS's own screens, as on play.openg2p.org) | PBMS → celery worker → `RefugeeHouseholdDB` adapter; `beneficiary_list.py` collect | `g2p_enrollment_cycle`, `g2p_beneficiary_list` (pbms), `beneficiary_list_details` (pbms_bgtask), `g2p_refugee_eligibility_result` |
| 8 | Disbursement cycle (Awaiting approval → Open for distribution → Closed) | PBMS | Odoo › Disbursement Cycles › Create New Cycle (with a cycle end) | `disbursement_cycle.py`, `wizards/disbursement_cycle_wizard.py` | `g2p_disbursement_cycle` |
| 9 | Entitlements and approval | PBMS | Odoo › the cycle › View › Create New Version; then Approvals | PBMS worker (the programme's Entitlement Rule) → `beneficiary_list.py` collect | `g2p_refugee_entitlement` |

Traces for each are in **05** (registry) and **07** (PBMS).

## 5. Where execution starts

There are three "starting points", depending on how far down you look.

### 5.1 The operator's starting point: `refugee-registry/run.sh`

```bash
cd refugee-registry
./run.sh              # bring up everything
./run.sh demo-seed    # optional: load the demo dataset
```

`run.sh` with no argument calls `start()`, which runs, in order:
`platform_up → db_up → seed_master_data → build images → pbms_up → pbms_addon →
compose up → wait for staff API → seed → seed_admin_user → restart UI → status`.
Every step is explained in **02 §run.sh**.

### 5.2 The container's starting point: each image's `CMD`

| Container | What starts | First thing it does |
|---|---|---|
| `refugee-registry-staff-api` | `python3 -m openg2p_registry_staff_api.main migrate; gunicorn …main:app --workers 2` | **Runs migrations on every start** (creates any missing table/column), then serves HTTP on :8000 |
| `refugee-registry-celery` / `-celery-beat` | `python3 /app/run_celery.py` with `CELERY_APP` / `CELERY_OPTS` | Worker consumes `registry_worker_queue`; beat scans for pending work and enqueues it |
| `refugee-pbms-odoo` | Bitnami Odoo entrypoint | First start bootstraps the `pbms` database with `g2p_pbms`; our addons are installed afterwards by `run.sh pbms_addon` |
| `refugee-pbms-celery-worker` / `-beat` | PBMS celery (`openg2p_bg_task_*`) | Beat polls the Odoo table `g2p_beneficiary_list` every 5 s; worker evaluates eligibility/entitlements |
| `refugee-registry-staff-ui` | `node server.js` (Next.js standalone) | Serves :3000 |

### 5.3 The Python process's starting point: `main.py` and the Initializers

Inside the registry staff API, `openg2p_registry_staff_api/main.py` (in the base
image) does, top to bottom:

```python
_ext = os.environ["REGISTRY_EXTENSION_MODULE"]          # = openg2p_registry_refugee_extension
sys.modules["openg2p_registry_extensions"] = import_module(_ext)   # THE ALIAS
...
IAMInitializer()
CoreInitializer()
ExtensionsInitializer()     # = openg2p_registry_extensions.app.Initializer = OUR app.py
initializer = Initializer() # the staff API's own; its DB settings win because it runs last
PingInitializer()
app = initializer.return_app()
# middleware: Audit → CSRF → ValidateAndRefreshToken → ResolvePermission → DataPolicy → app
```

Constructing an `Initializer` calls its `initialize()`. So **our
`refugee-extension/src/openg2p_registry_refugee_extension/app.py`
`Initializer.initialize()` is the first line of RPCMS code that runs** in the API
process. It installs our intake override, registers our services and mounts the
bulk-import routes. On `migrate`, its `migrate_database()` creates our tables.
Full detail in **04 §app.py**.

The celery worker aliases the extension the same way, but does **not** construct
our Initializer — it resolves our domain services by name only. That difference
matters when debugging (05 Trace C).

## 6. The directory tree

```
<project root>
├── refugee-registry/      THE DELIVERABLE — registry extension, mocks, compose, run.sh, UI overlay
├── rpcms-pbms/            our fork of pbms-connectors — PBMS addons + registry adapter + PBMS images
├── refs/                  READ-ONLY upstream clones: registry-platform, pbms, pbms-connectors
├── dev/ref-stack/registry-platform/   REQUIRED working checkout; run.sh boots the platform stack from it
├── docs/                  project docs (this KT is docs/kt/)
└── CLAUDE.md
```

`dev/ref-stack/registry-platform` is not read-only like `refs/`: it is the
checkout whose `functional-testing/docker/docker-compose.gate.yaml` creates the
platform stack, and whose `ui/staff-ui` the UI overlay is built from. It carries
one local change (Keycloak published on :8080). Do not delete or re-clone it.

## 7. Deliberately not built

* **Payments.** No disbursement, no G2P Bridge (R1).
* **ProGres eKYC.** ProGres is never asked for a profile (R2).
* **A separate RPCMS application.** One existed (`:18200` console) and was retired
  because the client wanted every step in the product that owns it.
* **A mock PBMS.** Replaced by the real PBMS.
* **The shared assistance ledger.** Retired 17 Dec 2026 (DECISIONS C1): one
  partner serves a zone, so a cross-partner ledger had nothing left to catch.
  The tables and ORM models are kept, dormant; the registers are off the
  screens and the duplicate pre-check is gone. PBMS guards double-dipping
  itself: no overlapping cycles in one programme, one share per person per cycle.
