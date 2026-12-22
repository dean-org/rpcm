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
  `g2p.bgtask.summary.wizard.get_beneficiaries`, which POSTs to PBMS's staff API
  (`ir.config_parameter` `g2p_pbms.staff_portal_api_url`).
  **`views/bgtask/bgtask_view.xml`** (18 Dec 2026, version 3.1.3) places it on
  the cycle *View › Beneficiaries* tab for `refugee_household`, and the
  template has a refugee column set (household ID, ProGres ID, size, children,
  female, male, aged 60+, zone, programmes). Upstream placed it for farmers,
  households and disability only; the fork had dropped that file with those
  registers, so the tab was empty.
* **The staff API settings.** PBMS's *View* screen (Statistics and
  Beneficiaries) needs `g2p_pbms.staff_portal_api_url` and
  `g2p_pbms.keymanager_sign_application_id`; neither was set, and the screen
  raised an error as soon as a list existed. `g2p_refugee_programme`'s
  `hooks.rpcms_default_pbms_settings` fills them **once, only if empty**, on
  install and in migration `17.0.1.0.5`: `http://refugee-pbms-staff-api:8000`
  (or `RPCMS_PBMS_STAFF_API_URL`) and `rpcms-pbms`. The Statistics tab shows
  PBMS's generic household figures (rooms, under-5s …), which read 0 for this
  register.

### 3.3 `g2p_refugee_programme` — the RPCMS addon ★

Manifest: depends on `g2p_pbms`, `g2p_registry_type_addon`,
`g2p_beneficiary_authentication` and `muk_web_theme` (the look of
play.openg2p.org, 18 Dec 2026); needs `psycopg2`; `post_init_hook` syncs
locations and publishes the lists.

**Since 18 Dec 2026 a refugee programme is run the way OpenG2P's own demo
(play.openg2p.org) runs one, on PBMS's standard screens:**

1. *Programs › Create Program*, with PBMS's tabs: **Eligibility Rules**,
   **Entitlement Rules**, Enrolment / Disbursement Workflow. In plain words
   (18 Dec 2026, `views/rule_view.xml`): an eligibility rule is a *household
   field*, a *comparison*, a *value* and an *effect* (Must match / Leave out);
   its name ("Household size at least 5"), PBMS's domain and the **SQL query**
   shown under it are written from those. The entitlement rule asks only
   **Amount** and **Who receives it** (sets PBMS's multiplier), and for a
   group of members (children, elderly, adults) **How it is given** (22 Dec
   2026): *To each of them* (amount × the count, one line per person) or
   *Once per household* (one amount per household that has at least one of
   them, one line, the head collects). *Program Benefit
   Codes* is hidden on refugee programmes: RPCMS makes the one code itself,
   since every amount is money from the AMP record.
2. *Enrolment Cycles › Create New Cycle* → a list (PBMS checks eligibility) →
   *View* (Statistics / Beneficiaries / Approval History) → *Approvals*.
3. *Disbursement Cycles › Create New Cycle* (with a **cycle end**, ours) → a list
   (PBMS computes entitlements) → *Approvals*.
4. *Distribution* (ours) opens once that list is approved.

What stays ours on the programme form: the Funding group (AMP), the Refugee
group (dates, benefit type, target locations), Budget, the *Partners* tab with
*Link partner*, a read-only *Household results* tab (✓/✗ per rule), the
"Next step" line, and the double-dip checks. Gone: our Run / Refresh / Approve
eligibility buttons, our rule builder, the *Cycles & entitlements* tab and the
cycle's Activate / Assign / Refresh buttons.

| File | Model | What it adds |
|---|---|---|
| `models/currency.py` | `rpcms.money.fields` (**new**) | **The currency, configured not compiled in.** `currency_code(env)` reads `ir.config_parameter` `rpcms.currency_code` (default UGX); `money(env, amount)` formats every sentence. The mixin adds a read-only `rpcms_currency`, shown once beside a group of amounts. **Field labels carry no currency**: Odoo fixes `string` at class definition, and rewriting it in a mixin's `fields_get` does not work for a model extended with `_inherit` — the extended model comes first in the MRO, so the mixin's method never runs |
| `models/rpcms_db.py` | — (helpers) | **All cross-database SQL.** `connect(var)` / `rows(var, sql)` over `RPCMS_REGISTRY_DSN`, `RPCMS_MASTER_DATA_DSN`, `RPCMS_BGTASK_DSN` (psycopg2). `registry_partners()`, `partner_blockers()`, `programme_households(code)`, `count_programme_households`, `count_programme_households_at(code, location_code)` (the unlink message) — since 8 Dec 2026 all three select through `_ENROLLED`, an `EXISTS` on the registry's `g2p_rpcms_programme_enrolments` (ACTIVE only), because a household may be in several programmes — `partner_area_code` (a partner's zone), `list_registrants(list_id)` (reads `beneficiary_list_details`), `RULE_FIELDS` (adds `number_of_elderly_members` *Members aged 60+*, 8 Dec 2026), `RULE_OPERATORS`, `rule_text`, `domain_holds(domain, row)` and `explain_rule(rule, row)` (18 Dec 2026: evaluate a PBMS rule domain on a household, three-valued — unknown field gives `?`), `domain_for(field, op, value)` → `"[('field', 'op', value)]"`, `BENEFIT_TYPES` (adds `ELDERLY_SUPPORT` *Elderly Support (Pension)*, mapped to PBMS's `CASH_DIGITAL` in `PBMS_BENEFIT_TYPE`). **22 Dec 2026:** `entitlement_terms(code, group, given, domain)` / `read_entitlement_terms(multiplier, domain)` turn *Who receives it* + *How it is given* into PBMS's multiplier and domain and back (*once* = no multiplier plus a `(<count>, '>', 0)` leaf; nothing extra is stored on the rule); `recipient_count_field` and `line_group` give the list and the distribution the same answer. `benefit_code_for(name)`, `md_benefit_types()`, `md_save_benefit_type()`, `md_delete_benefit_type()` read and write Master Data's `ASSISTANCE_TYPE` list directly, like `rpcms_publish_to_master_data` |
| `models/amp_record.py` | `g2p.amp.record` (**new**) | **The AMP section.** A donor commitment: `donor_name` (free text — there is no donor code list and a new donor can appear at any time), `commitment_amount`, `state` draft/committed/closed, and `name`, the reference `ir.sequence` generates (`AMP-UG-<year>-NNNNN`). Stores `programme_count`, `amount_allocated` (the sum of its programmes' shares), `amount_available` and `is_available` (money left; the Funding dropdown's domain), and computes `amount_assigned` (from the programmes' entitlements), `amount_delivered` (from the registry ledger), `household_count` and a one-line `usage_note`. **Several programmes may draw on one record since 8 Dec 2026**, each with its own share; the commitment cannot be lowered below what is allocated. Refuses to be deleted, closed or put back to draft while a programme uses it. Menu *AMP*, next to Programs |
| `models/benefit_type.py` | `g2p.refugee.benefit.type` (**new**, 22 Dec 2026) | **The benefit types, editable.** Menu *Master Data › Benefit types* (admins): a list with Add, rename and reorder in place, and Delete. Saved to Master Data's `ASSISTANCE_TYPE` list, which the programme's *Benefit type* dropdown and the registry's same-benefit check already read. The code is made from the name (`Shelter support` → `SHELTER_SUPPORT`) and **never changes once created** — programmes and the registry hold it; a type a programme uses cannot be deleted. Opening the menu first copies in what Master Data has (`rpcms_sync_from_master_data`), so a type added there appears here |
| `models/location.py` | `g2p.refugee.location` (**new**) | PBMS's copy of the Master Data hierarchy (`code`, `name`, `level`, `parent_id`, `complete_name`). `rpcms_sync_from_master_data()` reads `master_data.g2p_geo_level_values`. Menu *Master Data › RPCMS Locations* |
| `models/program.py` | `g2p.program.definition` (**inherited**) | The refugee programme: dates, benefit type, amount per household, budget, target locations, rules, partners, results, entitlements, computed next step and budget. **`_rpcms_serving_by_zone()`** (8 Dec 2026): zone → *"Name (REF), …"* of the linked partners working there — who serves a household, worked out the same way as the registry's assignment screen. **Funding**: `rpcms_amp_record_id` (the AMP record it draws on, offered only while it has money left) with `rpcms_donor_name` related to it; `rpcms_total_amount`, "Amount allocated to this programme", **typed** - its share of the record - and `rpcms_amp_available`, what the record would have left, live; `rpcms_amount_delivered` read from the registry ledger. `_check_rpcms_amp_share` keeps the shares of all programmes on one record within its commitment (since 8 Dec 2026; until then a UNIQUE index made it one record per programme, and the programme took the whole commitment). Step 1 of the next step now requires an AMP record. `create`/`write` → `_rpcms_provision` and `rpcms_publish_to_master_data`. **`_rpcms_provision` only adds what is missing** (18 Dec 2026): the "OPM approval" stages, the `-BEN` benefit code, the `-ENT` entitlement rule (quantity 0), rule 1 `-SCOPE` (*households assigned to this programme*) and, for a brand-new programme only, rule 2 `-SIZE` (*Household size at least 5*); it never rewrites what an officer changed. **The amount per household is the quantity of the programme's entitlement rule** (`rpcms_benefit_amount` is computed from it) and **who receives it is the rule's multiplier** (`rpcms_recipient`, computed and stored), and **how it is given** (`rpcms_given`, *each* / *once*, 22 Dec 2026) is read from the rule too; the budget note and the amount label follow both. **No cap since 22 Dec 2026**: PBMS computes `min(amount × count, max_quantity)`, and the cap used to be the per-household amount, so *150,000 to each child* became 150,000 shared by three. `rpcms_uncap_benefit_codes()` sets `max_quantity` 0 on refugee programmes' codes. A code change moves rule 1 (`_rpcms_move_scope`). `_rpcms_rules_snapshot()` is what a new enrolment list stores. Button: *Link partner* (Partners tab) |
| `models/pbms_rules.py` | `g2p.eligibility.rule.definition`, `g2p.entitlement.rule.definition` (**inherited**, 18 Dec 2026) | **Guards on PBMS's own rule tabs** for refugee programmes. Eligibility: rule 1 (`rpcms_scope`) cannot be removed or rewritten; every other rule must be number 2 or later and **narrow** it (`INTERSECT` / `EXCEPT`, the default) — a `UNION` would let in households not assigned to the programme. Entitlement: **one rule per programme**; quantity ≥ 0 and within the programme's allocation; multiplier empty (per household) or a recipients field; **who receives it and how it is given** cannot change once the programme has distributed aid (`write()` compares the pair before and after) |
| `models/eligibility_rule.py` | `g2p.refugee.eligibility.rule` | **Retired 18 Dec 2026** (our old rule builder). Kept only so Odoo keeps its table and rows; nothing reads or writes it |
| `models/agency_link.py` | `g2p.agency.program.benefit.codes` (**inherited**) | **The partner gate** in `create()`: refuses a partner with any `partner_blockers` (read live from the registry); refuses duplicates; republishes lists. **`action_rpcms_unlink`** (25 Nov 2026) takes a partner off a programme. **Allowed** since 8 Dec 2026 — nothing in the register points at the link. Its notification says how many of the programme's households in that partner's zone are still served by another partner, or (a warning) that they now have no partner until one working there is linked |
| `wizards/link_partner_wizard.py` | `g2p.refugee.link.partner.wizard` + `…wizard.line` (**new**) | **A list, not a dropdown** (25 Nov 2026): a `Selection`'s options are baked into the cached form view, so a partner validated after the dialog was first opened did not appear until the page was reloaded. Transient lines are rebuilt by `default_get` every time, and several partners can be linked at once. Status is `Compliant` / `Not compliant` / `Already linked` / `Zone not its own` — the reasons live on the partner's own record. **`Zone not its own`** (10 Dec 2026): another registry partner works in the same zone (`rpcms_db.zone_rivals`; one partner per zone, across all programmes); not tickable, and `agency_link.create` refuses it too. Two linked partners in one zone, left from before the rule, show in *Served by* followed by `program.CLASH_NOTE`. `action_link` **creates or updates the PBMS `g2p.agency` from the registry record** (`agency_mnemonic = PRT-…`), then creates the link |
| `wizards/settings_wizard.py` | `rpcms.settings` (**new**) | **The RPCMS settings dialog**, at PBMS › Master Data › RPCMS Settings. Currently one setting: the currency. Writes `ir.config_parameter` `rpcms.currency_code` through `set_param`, so a deployment that sets the parameter another way is unaffected. It exists because Odoo only exposes `ir.config_parameter` under Settings › Technical, which is **hidden unless developer mode is on** — the setting was configurable and unreachable at once. The preview shows the typed code, not the saved one; refuses a blank or a code with a space; and the form says in as many words that the change **relabels and converts nothing**, and that the registry's own labels are set separately |
| `models/beneficiary_list.py` | `g2p.beneficiary.list` (**inherited**) | `rpcms_rules_snapshot` (the programme's PBMS rules when the list was made), `rpcms_collected`. **A refugee disbursement list may be approved (since 18 Dec 2026), but `write()` turns PBMS's `envelope_creation_status = pending` into `not_applicable`, so PBMS's payment producer never picks it up — the code that enforces "never pays"**; `create` refuses a disbursement list on a closed cycle. The *Household results* explanation evaluates each PBMS rule's domain on the household (`rpcms_db.explain_rule`: ✓ / ✗ / ? when a field is unknown). **`_rpcms_collect`** reads results back: eligibility → `g2p.refugee.eligibility.result`; entitlements → `g2p.refugee.entitlement`, each with `serving_partners` from `_rpcms_serving_by_zone()`. `_cron_rpcms_collect` every minute |
| `models/result.py` | `g2p.refugee.eligibility.result`, `g2p.refugee.entitlement` (**new**) | The per-household outcomes RPCMS shows. `serving_partners` (*Served by*, 8 Dec 2026) — who served it when the result was collected; `partner_ref` (*Registered by*) is kept, hidden by default |
| `models/disbursement_cycle.py` | `g2p.disbursement.cycle` (**inherited**) | `rpcms_end_date` (from the Create New Cycle dialog, `wizards/disbursement_cycle_wizard.py`; cycles of one programme cannot overlap). `rpcms_state` *Distribution status*, **computed** (18 Dec 2026): *Awaiting approval* → *Open for distribution* once a list of the cycle is APPROVED → *Closed* after **Close cycle** (`rpcms_closed`; refused while entitlements are computing). Header: *Distribution*, *Close cycle* |
| `data/amp_sequence.xml` | `ir.sequence` | `AMP-UG-%(year)s-` padded to 5, starting at **731** so a fresh demo issues the references the deck and the signed-off mock show. `reset_demo` puts the counter back |
| `data/cron.xml` | `ir.cron` ×2 | "collect eligibility results and entitlements" — every **1 minute**; "sync locations and publish programme lists" — every **1 hour** |
| `views/*.xml` | | Programme form: PBMS's tabs plus *Partners* and *Household results*; our fields read-only until the pencil (as PBMS's own); cycle form header; results lists; locations |
| `security/ir.model.access.csv` | | Access rights for the new models |
| `views/rule_view.xml` | eligibility / entitlement rule forms and lists (**inherited**) | 18 Dec 2026. For refugee programmes the eligibility rule form shows *Household field / Comparison / Value / Effect* (`rpcms_field`, `rpcms_operator`, `rpcms_value`, `rpcms_effect`, stored in `pbms_rules.py` and kept in step with `pbms_domain` both ways) and the read-only `rpcms_sql_query` (`rule_sql()` in `rpcms_db.py`, the shape the registry adapter runs; rule 1 is an `EXISTS` on `g2p_rpcms_programme_enrolments`). PBMS's mnemonic and set operator are hidden (filled by `default_get` / `create`). The entitlement form shows *Amount* and *Who receives it* (`rpcms_recipient`, inverse sets `multiplier`); code, benefit code, registry and domain are defaulted from the programme. Lists: PBMS's technical columns are optional (hidden) |
| `migrations/17.0.1.0.x/post-migrate.py` | | Run by `./run.sh pbms` (module upgrade). `.0.2` drops the one-programme-per-AMP-record UNIQUE index; **`.0.3`** (8 Dec 2026) rewrites `'programme_code'` → `'enrolled_in'` in the eligibility and entitlement rules whose mnemonic ends in `-SCOPE` / `-ENT`, leaving hand-made rules alone. **`.0.5`** (18 Dec 2026) marks each programme's `-SCOPE` rule `rpcms_scope`, sets other rules to `INTERSECT` where they were not narrowing, and sets each cycle's `rpcms_closed` / `rpcms_state` (a cycle without an approved list becomes *Awaiting approval*). **`.0.6`** (18 Dec 2026) reads each older rule's condition back from its domain (`rpcms_backfill_conditions`) and gives it a plain name. **`.0.7`** (22 Dec 2026) removes the cap from every refugee programme's benefit code (`rpcms_uncap_benefit_codes`). `__manifest__.py` is at `17.0.1.0.7` |

### 3.4 `pbms_theme_extension`

Upstream PBMS branding (login page, favicon, window title, company/user fields).
**Since 18 Dec 2026 the look is MuK's** (`muk_web_theme`: the left apps bar and
the #243742 / #5D8DA8 colours of play.openg2p.org). `static/src/css/style.css`
no longer paints over it — the black bar, the centred logo and the orange/navy
buttons are gone; it keeps one rule, the full-width form sheet. The history
below is why the notification overrides existed:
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
`g2p_refugee_programme` depends on it: each distribution line
(`g2p.refugee.distribution`, one per person who receives a share) inherits the
mixin, and the person collecting proves their own ProGres ID by biometrics
before it is marked distributed. See [13](13-biometric-distribution-esignet.md).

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
| `domain.py` | Compiles an Odoo-style `pbms_domain` string (`[('enrolled_in', '=', 'PRG-…')]`) into a SQLAlchemy WHERE clause (or a DCI expression). Unchanged upstream logic: `_sql_op` is `column == value`, so a custom comparator on the column decides what `==` means |
| `computations/refugee_household.py` | **`RefugeeHouseholdDB`** (`model = G2PRegisterRefugeeHousehold`): plain `RegistryDB` eligibility (the cross-partner duplicate rule was removed with the ledger, 17 Dec 2026). `RefugeeHouseholdDCI`: `reg_type = "RefugeeHousehold"` (unused: connector is `db`) |
| `models/register_refugee_household.py` | SQLAlchemy mapping of **`g2p_register_refugee_households`** in the *registry* database, including `number_of_elderly_members` and `programmes`. **`enrolled_in`** (8 Dec 2026): a `hybrid_property` with the `EnrolledIn` comparator — `eq`, `ne`, `in_`, `not_in` become an `EXISTS` (or `NOT EXISTS`) on `g2p_rpcms_programme_enrolments` with `status = 'ACTIVE'`. This is what the scope rule `[('enrolled_in', '=', code)]` compiles to (`test/test_enrolled_in.py`) |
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
