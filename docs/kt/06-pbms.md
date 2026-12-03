# 06 — PBMS, module by module

## 1. What PBMS is made of

OpenG2P PBMS 4.0 is **three cooperating programs and two databases**:

```
              ┌──────────────────────────── refugee-pbms-postgres ───────────────────────────┐
              │   pbms  (Odoo's tables)                    pbms_bgtask  (worker output)       │
              └────▲──────────────▲─────────────────────────────▲──────────────────────▲─────┘
                   │ ORM          │ SQL: poll / update status   │ SQL: write details   │ SQL: read
 ┌─────────────────┴───┐   ┌──────┴───────────────┐   ┌─────────┴────────────┐  ┌──────┴──────────────┐
 │ refugee-pbms-odoo   │   │ refugee-pbms-celery- │   │ refugee-pbms-celery- │  │ refugee-pbms-       │
 │ Odoo 17 back office │   │ beat  (producer,     │──▶│ worker  (eligibility │  │ staff-api (bg-task  │
 │ + OUR 4 ADDONS      │   │ every 5 s)           │   │ + entitlements)      │  │ API, search)        │
 └─────────┬───────────┘   └──────────────────────┘   └─────────┬────────────┘  └─────────────────────┘
           │ SQL (RPCMS_*_DSN)                                   │ SQL via OUR ADAPTER
           ▼                                                     ▼
    refugee_registry, master_data  (platform Postgres)     refugee_registry
```

* **Odoo** is where a programme officer works: programmes, rules, partners,
  cycles. It creates *work* (a `g2p.beneficiary.list`) but **never evaluates a
  rule itself**.
* **Celery beat** polls the Odoo table `g2p_beneficiary_list` directly every
  `BG_TASK_CELERY_BEAT_PRODUCER_FREQUENCY = 5` s and enqueues lists that are pending.
* **Celery worker** evaluates eligibility and computes entitlements, reading the
  **registry database** through the **registry adapter**, and writes the outcome
  to `pbms_bgtask`.
* **Staff API** (:18070) serves the same adapter over HTTP (`search_beneficiaries`).
  RPCMS's own screens do not use it.

## 2. Our fork: `rpcms-pbms/`

`rpcms-pbms/` is our fork of upstream **`pbms-connectors`** (the repo that holds
PBMS's registry layer). Upstream `pbms` itself is never forked — its images are
used as bases.

```
rpcms-pbms/
├── odoo/                         Odoo addons, copied into the Odoo image
│   ├── g2p_registry_type_addon/     which registers PBMS offers  (refugee_household only)
│   ├── g2p_registry_addon/          the read-only refugee-household model + Base Registry menu
│   ├── g2p_refugee_programme/     ★ THE RPCMS ADDON: programmes, rules, partner gate, cycles, results
│   └── pbms_theme_extension/        branding / login page (upstream, unchanged in purpose)
├── extensions/registry-adapters/ ★ Python package installed into the celery + staff-api images
├── docker/                       odoo/, celery/, staff-portal-api/ Dockerfiles (thin, pinned rc.22)
├── helm/openg2p-pbms/            deployment chart (not used locally)
├── test/                         4 test files (11 §Tests)
└── .github/workflows/            upstream CI (pin + register-config checks)
```

## 3. The Odoo addons

Installed, in dependency order, by `run.sh pbms_addon` over JSON-RPC:
`g2p_registry_type_addon` → `g2p_registry_addon` → `g2p_refugee_programme`.
Edits only take effect after the image is rebuilt **and** the addon is upgraded —
`./run.sh pbms` does both (it recreates stale containers, then upgrades).

### 3.1 `g2p_registry_type_addon` — the register list

`models/registry_type.py`: `G2PRegistryType` has **one** member,
`REFUGEE_HOUSEHOLD = "refugee_household"`, and `G2PTargetModelMapping` maps it to
`g2p.register.refugee_households`. Upstream offered farmer, household and
disability; they were removed so nobody can pick a register with no data behind
it. A programme's `target_registry` is this value.

### 3.2 `g2p_registry_addon` — the household model PBMS can see

* `models/registry.py` — abstract `g2p.registry` (adds `internal_record_id`).
* `models/refugee_household.py` — `g2p.register.refugee_households`, **`_auto =
  False`**: Odoo creates no table for it. Its fields mirror the registry's
  household columns (identity, composition, settlement location) — and nothing
  from ProGres.
* `views/registry/refugee_household_registry_view.xml`, `views/menu.xml` — the
  *Base Registry › Refugee Household* screen.
* `static/src/js/beneficiaries_widget.js` — upstream widget calling
  `g2p.bgtask.summary.wizard.get_beneficiaries`, which POSTs to the staff API URL
  in `ir.config_parameter` `g2p_pbms.staff_portal_api_url` — **unset in this
  database**, so that widget has nothing to call (12 §Inconsistencies).

### 3.3 `g2p_refugee_programme` — the RPCMS addon ★

Manifest: depends on `g2p_pbms` and `g2p_registry_type_addon`; needs `psycopg2`;
`post_init_hook` syncs locations and publishes the lists.

| File | Model | What it adds |
|---|---|---|
| `models/currency.py` | `rpcms.money.fields` (**new**) | **The currency, configured not compiled in.** `currency_code(env)` reads `ir.config_parameter` `rpcms.currency_code` (default UGX); `money(env, amount)` formats every sentence. The mixin adds a read-only `rpcms_currency`, shown once beside a group of amounts. **Field labels carry no currency**: Odoo fixes `string` at class definition, and rewriting it in a mixin's `fields_get` does not work for a model extended with `_inherit` — the extended model comes first in the MRO, so the mixin's method never runs |
| `models/rpcms_db.py` | — (helpers) | **All cross-database SQL.** `connect(var)` / `rows(var, sql)` over `RPCMS_REGISTRY_DSN`, `RPCMS_MASTER_DATA_DSN`, `RPCMS_BGTASK_DSN` (psycopg2). `registry_partners()`, `partner_blockers()`, `programme_households(code)`, `count_programme_households`, **`programme_delivered(code)`** (sums the registry ledger's `value_ugx` for that programme's households), `list_registrants(list_id)` (reads `beneficiary_list_details`), `RULE_FIELDS`, `RULE_OPERATORS`, `rule_text`, `explain(rule, household)`, `domain_for(field, op, value)` → `"[('field', 'op', value)]"`, `BENEFIT_TYPES` |
| `models/amp_record.py` | `g2p.amp.record` (**new**) | **The AMP section.** A donor commitment: `donor_name` (free text — there is no donor code list and a new donor can appear at any time), `commitment_amount`, `state` draft/committed/closed, and `name`, the reference `ir.sequence` generates (`AMP-UG-<year>-NNNNN`). Computes `amount_assigned` (from the programme's entitlements), `amount_delivered` (from the registry ledger), `amount_uncommitted`, `household_count`, `is_available` and a one-line `usage_note`. Refuses to be deleted, closed or put back to draft while a programme uses it. Menu *AMP*, next to Programs |
| `models/location.py` | `g2p.refugee.location` (**new**) | PBMS's copy of the Master Data hierarchy (`code`, `name`, `level`, `parent_id`, `complete_name`). `rpcms_sync_from_master_data()` reads `master_data.g2p_geo_level_values`. Menu *Master Data › RPCMS Locations* |
| `models/program.py` | `g2p.program.definition` (**inherited**) | The refugee programme: dates, benefit type, amount per household, budget, target locations, rules, partners, results, entitlements, computed next step and budget. **Funding**: `rpcms_amp_record_id` (the AMP record it draws on) with `rpcms_donor_name` / `rpcms_amp_commitment` related to it, and `rpcms_amount_delivered` read from the registry ledger. The budget is written from the commitment (`_rpcms_amp_total`, in `create`/`write` as well as the onchange, because JSON-RPC fires no onchange) and is read-only once a record is chosen. **A UNIQUE index on `rpcms_amp_record_id` is the one-to-one rule** — NULLs are distinct, so programmes with no record are unaffected. Step 1 of the next step now requires an AMP record. `create`/`write` → `_rpcms_provision` and `rpcms_publish_to_master_data`. Buttons: *Link partner*, *Run eligibility*, *Refresh results*, *Approve eligibility* |
| `models/eligibility_rule.py` | `g2p.refugee.eligibility.rule` (**new**) | The rule builder: `field` (household_size, number_of_children, female, male), `operator`, integer `value`, `enabled`, `rule_text`. Editing marks the programme `rpcms_rules_changed` |
| `models/agency_link.py` | `g2p.agency.program.benefit.codes` (**inherited**) | **The partner gate** in `create()`: refuses a partner with any `partner_blockers` (read live from the registry); refuses duplicates; republishes lists. **`action_rpcms_unlink`** (25 Nov 2026) takes a partner off a programme — **refused while it still serves households under that programme** (`count_partner_programme_households`), because their register rows carry the pair |
| `wizards/link_partner_wizard.py` | `g2p.refugee.link.partner.wizard` + `…wizard.line` (**new**) | **A list, not a dropdown** (25 Nov 2026): a `Selection`'s options are baked into the cached form view, so a partner validated after the dialog was first opened did not appear until the page was reloaded. Transient lines are rebuilt by `default_get` every time, and several partners can be linked at once. Status is `Compliant` / `Not compliant` / `Already linked` — the reasons live on the partner's own record. `action_link` **creates or updates the PBMS `g2p.agency` from the registry record** (`agency_mnemonic = PRT-…`), then creates the link |
| `wizards/settings_wizard.py` | `rpcms.settings` (**new**) | **The RPCMS settings dialog**, at PBMS › Master Data › RPCMS Settings. Currently one setting: the currency. Writes `ir.config_parameter` `rpcms.currency_code` through `set_param`, so a deployment that sets the parameter another way is unaffected. It exists because Odoo only exposes `ir.config_parameter` under Settings › Technical, which is **hidden unless developer mode is on** — the setting was configurable and unreachable at once. The preview shows the typed code, not the saved one; refuses a blank or a code with a space; and the form says in as many words that the change **relabels and converts nothing**, and that the registry's own labels are set separately |
| `models/beneficiary_list.py` | `g2p.beneficiary.list` (**inherited**) | `rpcms_rules_snapshot`, `rpcms_collected`. **`action_approve_stage` refuses a refugee disbursement list — the code that enforces "never pays"**; `create` refuses a disbursement list outside an Active cycle. **`_rpcms_collect`** reads results back: eligibility → `g2p.refugee.eligibility.result`; entitlements → `g2p.refugee.entitlement`. `_cron_rpcms_collect` every minute |
| `models/result.py` | `g2p.refugee.eligibility.result`, `g2p.refugee.entitlement` (**new**) | The per-household outcomes RPCMS shows |
| `models/disbursement_cycle.py` | `g2p.disbursement.cycle` (**inherited**) | `rpcms_state` Draft → Active → Closed (one active per programme); `action_rpcms_assign` creates an entitlement list; budget warning |
| `data/amp_sequence.xml` | `ir.sequence` | `AMP-UG-%(year)s-` padded to 5, starting at **731** so a fresh demo issues the references the deck and the signed-off mock show. `reset_demo` puts the counter back |
| `data/cron.xml` | `ir.cron` ×2 | "collect eligibility results and entitlements" — every **1 minute**; "sync locations and publish programme lists" — every **1 hour** |
| `views/*.xml` | | Programme form tabs (*Eligibility rules*, *Partners*, *Household results*, *Cycles & entitlements*), cycle form, results lists, locations |
| `security/ir.model.access.csv` | | Access rights for the new models |

### 3.4 `pbms_theme_extension`

Upstream PBMS branding (login page, favicon, window title, company/user fields).
No RPCMS behaviour, but it **does** style notifications, and that mattered:
Odoo 17 draws a toast as a *white body with a coloured left border*, while this
theme's `.bg-success/.bg-info/.bg-warning .o_notification_body` rules are from
an older Odoo that coloured the whole body. They match nothing now, so the body
stays white — and the theme also forced `.o_notification_close { color: #fff }`,
making the close X **white on white**. Fixed 24 Nov (navy `#2a477a`), marked
`RPCMS FIX:` in `static/src/css/style.css`.

Its assets are in `web.assets_backend`, so a change here needs the module
upgraded *and* the compiled bundle regenerated — `run.sh pbms_addon` now
upgrades it (12 §4 has the three steps and how to verify what is really served).

### `g2p_beneficiary_authentication` (3 Dec 2026)

A generic addon, with nothing refugee-specific in it: an OpenID Connect
provider (MOSIP eSignet by default), an authentication log, the callback
`/g2p_beneficiary_auth/callback` and the mixin `g2p.beneficiary.auth.mixin`.
`g2p_refugee_programme` depends on it: the entitlement inherits the mixin and
proves the household's ProGres ID by biometrics before a handover. See
[13](13-biometric-distribution-esignet.md).

## 4. The registry adapter — `extensions/registry-adapters/`

Package `openg2p_bg_task_registry_adapters`, `pip install`ed into the PBMS
**celery** and **staff-api** images. It is how PBMS's worker reads a register.

| File | Role |
|---|---|
| `registers.py` | `REGISTERS = {register_value: (DBComputation, DCIComputation)}` — farmer, household, disability, **refugee_household → (RefugeeHouseholdDB, RefugeeHouseholdDCI)** |
| `factory/registry_factory.py` | `RegistryFactory.get_registry_class(target_registry)`: reads the connection for that register; `connector == "db"` ⇒ the DB class, else DCI |
| `config.py` | `get_connection(register, …)` from `REGISTRY_ADAPTERS_<REGISTER>_CONNECTOR` and `…_CONNECTION_STRING`. Empty string ⇒ unconfigured (only programmes on that register fail) |
| `connection.py`, `engine.py` | Connection objects; SQLAlchemy engines with `NullPool`, sync and async |
| `computations/_base.py` | `RegistryDB` (SQL against the register table) and `RegistryDCI` (HTTP DCI search). Methods: `iter_eligible_ids(rules)`, `fetch_by_ids`, `iter_priority_ids`, `entitlement_multipliers`, `search_beneficiaries` |
| `computations/_transport.py` | `iter_eligible_db` → `_combine_db`: each rule is `(pbms_domain, set_operator)`; the first rule's SELECT of `internal_record_id` is combined with the next by its operator (`INTERSECT`, `EXCEPT`, else `UNION`) and streamed in batches. RPCMS rules use `NONE` for the scope rule and `INTERSECT` for every rule after it. **Carries a fix for an upstream bug**: after the first compound operator the statement is a `CompoundSelect`, which upstream mis-handled, so three or more rules did not chain (`test/test_compound_rules.py`) |
| `domain.py` | Compiles an Odoo-style `pbms_domain` string (`[('programme_code', '=', 'PRG-…')]`) into a SQLAlchemy WHERE clause (or a DCI expression) |
| `computations/refugee_household.py` | **`RefugeeHouseholdDB`** (`model = G2PRegisterRefugeeHousehold`): `iter_eligible_ids` then drops duplicates via `CrossPartnerDuplicateRule` when configured. `RefugeeHouseholdDCI`: `reg_type = "RefugeeHousehold"` (unused: connector is `db`) |
| `models/register_refugee_household.py` | SQLAlchemy mapping of **`g2p_register_refugee_households`** in the *registry* database |
| `models/register_assistance_ledger.py` | Mapping of the registry's ledger, for the duplicate rule |
| `duplicate_rule.py` | `CrossPartnerDuplicateRule`: excludes households already in the ledger for (assistance type, cycle). **Off**: `REGISTRY_ADAPTERS_DUPLICATE_ASSISTANCE_TYPE/_CYCLE_CODE` are empty |
| `computations/_summary.py` | `HouseholdSummaries` — composition statistics into `beneficiary_list_summary_household` |
| `schema/*.py`, `dci.py`, `computations/farmer.py` etc. | Payload schemas; DCI client; the upstream registers, kept |

Environment for the refugee register (both celery and staff API):

```
REGISTRY_ADAPTERS_REFUGEE_HOUSEHOLD_CONNECTOR         = db
REGISTRY_ADAPTERS_REFUGEE_HOUSEHOLD_CONNECTION_STRING = postgresql://registry_user:functest123@postgres:5432/refugee_registry
```

## 5. Images

| Image | Dockerfile | Base | Adds |
|---|---|---|---|
| `refugee-pbms-odoo:local` | `rpcms-pbms/docker/odoo/Dockerfile` | `openg2p/openg2p-pbms-odoo-base:4.0.0-rc.22` | the four addons → `/opt/odoo/extraaddons/pbms-extensions/` |
| `refugee-pbms-staff-api:local` | `…/staff-portal-api/Dockerfile` | `…-staff-api-base:4.0.0-rc.22` | `pip install extensions/registry-adapters` |
| `refugee-pbms-celery:local` | `…/celery/Dockerfile` | `…-celery-base:4.0.0-rc.22` | same |

Built with context `rpcms-pbms/` from `refugee-registry/docker-compose.pbms.yaml`.

## 6. Configuration that matters (all in `docker-compose.pbms.yaml`)

| Variable | Container | Effect |
|---|---|---|
| `RPCMS_REGISTRY_DSN` | odoo | Addon reads partners and households from the registry |
| `RPCMS_MASTER_DATA_DSN` | odoo | Addon reads locations, **writes** `RPCMS_PROGRAMME` / `RPCMS_PARTNER` |
| `RPCMS_BGTASK_DSN` | odoo | Addon reads the worker's output |
| `REGISTRY_ADAPTERS_*` | celery-worker, staff-api | Which register reads which database |
| `BG_TASK_CELERY_WORKERS_G2P_BRIDGE_BASE_URL=http://bridge-disabled.invalid` | celery-worker | Payment path fails loudly if ever reached (R1) |
| `BG_TASK_CELERY_BEAT_PRODUCER_FREQUENCY=5` | celery-beat | Poll interval |
| `ODOO_BOOTSTRAP_MODULES=g2p_pbms`, `ODOO_SKIP_MODULES_UPDATE=yes`, `ODOO_WORKERS=0` | odoo | First-boot install; no auto-upgrade (run.sh does it); single process |
