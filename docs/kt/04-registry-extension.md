# 04 — The registry extension, module by module

**Package:** `openg2p_registry_refugee_extension`
**Source:** `refugee-registry/refugee-extension/src/openg2p_registry_refugee_extension/`
(abbreviated `ext/` below)
**Built into:** `refugee-registry-staff-api`, `-partner-api`, `-celery` images
(`pip install refugee-extension/`)
**Selected by:** `REGISTRY_EXTENSION_MODULE=openg2p_registry_refugee_extension`

## 1. The whole package at a glance

```
ext/
├── __init__.py                  __version__ = "0.1.0" (also the package version)
├── app.py                       ★ Initializer: wires everything in, creates the tables
├── config.py                    Settings (env prefix registry_extensions_)
├── connectors/                  the six external systems
│   ├── base.py                  abstract interfaces + result dataclasses
│   ├── http.py                  HTTP implementations (used for mocks AND real)
│   └── factory.py               get_connector(system), is_mock(system)
├── register_domain/             ★ what the PLATFORM looks up by name
│   ├── models/                  SQLAlchemy: 7 registers × 3 tables, enums
│   ├── schemas/                 Pydantic shapes, one set per register
│   ├── services/                domain hooks, the intake override, helpers
│   └── id_generator/            G2PIdGeneratorService (functional-ID prefixes)
├── meta_data/
│   ├── register-metadata/       9 SQL files: registers, sections, forms, tabs, labels
│   └── awe-integration/         which AWE policy each form/register uses
├── awe_meta_data/               the AWE policies themselves (go into the `awe` DB)
└── bulk_import/                 CSV household import
    ├── fields.py                what a column maps ONTO - read from the form
    ├── contract.py              shape check, mapping, the form's rules (pure)
    ├── models.py                staging tables + remembered mappings
    ├── service.py               the flow
    └── controller.py            the HTTP surface
```

## 2. How the platform finds this package — by NAME

The platform never imports `openg2p_registry_refugee_extension`. It imports a
**fixed name**, `openg2p_registry_extensions`, which `main.py` aliases to us:

```python
sys.modules["openg2p_registry_extensions"] = importlib.import_module(
    os.environ["REGISTRY_EXTENSION_MODULE"])
```

Then it builds **class names from the register mnemonic** and `getattr`s them.
This table is the contract. Break a name and nothing fails at startup — it
fails when that register is first used.

| The platform imports | and looks up | Caller (in `refs/registry-platform/core/.../`) | Our file |
|---|---|---|---|
| `openg2p_registry_extensions.app` | `Initializer` | staff API `main.py` | `app.py` |
| `….register_domain.models` | `G2PRegister<M>`, `G2PRegisterHistory<M>`, `G2PIntakeForm<M>` | `services/intake_form_data_service.py`, `g2p_register_service.py`, `g2p_register_history_service.py`, `g2p_register_domain_service.py`, `helpers/register_export.py`, … | `register_domain/models/*.py` |
| `….register_domain.schemas` | `G2PRegisterSchema<M>` | `intake_form_data_service.py`, `g2p_register_history_service.py` | `register_domain/schemas/*.py` |
| `….register_domain.services` | `G2PRegisterDomainService<M>` | `interfaces/g2p_register_domain_factory.py` | `register_domain/services/domain_services.py` |
| `….register_domain.id_generator` | `G2PIdGeneratorService` | `interfaces/g2p_id_generator_factory.py` | `register_domain/id_generator/` |

`<M>` is `register_mnemonic` from `g2p_register_definitions`, verbatim and
case-sensitive: `RefugeeHousehold`, `NGOPartner`, `SelfRelianceSurvey`,
`IdRenewalRequest`, `HouseholdMember`. (`AssistanceLedger` and
`AssistanceReferral` were retired on 17 Dec 2026: their definitions are deleted,
their classes and tables are kept, dormant.)

`tests/test_platform_contract.py` asserts every one of these names exists.

**The alias trap.** Import a submodule as `openg2p_registry_refugee_extension.x`
*and* as `openg2p_registry_extensions.x` in one process and it loads twice —
every ORM table is declared twice and the next query dies with *"Table … is
already defined for this MetaData instance"*. Inside the API this cannot happen
(only the alias is used). In a **script**, alias on the first line and import
only through the alias — `scripts/bulk_import.py` shows how. (HANDOVER §7.)

## 3. `app.py` — the Initializer (the first RPCMS code that runs)

### 3.1 `Initializer.initialize()` — runs when `main.py` constructs it

```python
super().initialize()               # openg2p_fastapi_common base
CoreInitializer().initialize()     # the platform core's services
_install_component_override(G2PRefugeeIntakeFormDataService(), G2PIntakeFormDataService)
SelfRelianceScoreService()         # registered; nothing calls it yet
RpcmsBulkImportService()
RpcmsHouseholdImportController().post_init()   # mounts /rpcms-household-import/*
```

* **Component registry.** `BaseService()` registers the instance in a global
  list; `X.get_component()` returns the **first** registered instance of class X.
  The core registers its `G2PIntakeFormDataService` before ours, so
  `_install_component_override` **moves ours to the front** of that list.
  Without it, every intake save would bypass ProGres, URSB and the NGO Bureau.
* **`post_init()`** is what calls `app.include_router(...)`. A controller
  constructed without it has methods but no routes (404 everywhere).

### 3.2 `Initializer.migrate_database()` — runs on `main.py migrate`, i.e. every container start

1. `create_migrate()` (SQLAlchemy `create_all`) for each register's three tables,
   **in dependency order**: households and partners → ledger → referrals →
   surveys → renewals → members.
2. The three bulk-import staging tables.
3. `_add_missing_columns([...])` — `create_all` creates missing *tables* but
   never missing *columns*; this adds any column the model has and the table
   lacks (`ALTER TABLE … ADD COLUMN IF NOT EXISTS`). **Additive only**: nothing
   is ever dropped or altered. Covers households, partners and the import tables.
4. The assignment tables: `g2p_rpcms_assignments` (the trail) and, since
   8 Dec 2026, `g2p_rpcms_programme_enrolments` with its partial unique index
   (03 §2.7). Both are also in `_add_missing_columns`.
5. `_backfill(...)` — idempotent data fixes: partners with NULL
   `validation_status` become `PENDING`; and (8 Dec 2026) each household's old
   `programme_code` becomes an ACTIVE enrolment (`enrolled_by = 'migration:
   programme_code'`) **only where that pair has no enrolment of any status**, so
   a later withdrawal is never undone; `programmes` is filled from the ACTIVE
   enrolments where empty; `number_of_elderly_members` is counted where empty
   and the household has members.

**Consequence:** renaming or retyping a column is *not* migrated. You would need
to write SQL yourself.

## 4. `config.py`

`Settings(CoreSettings)` with env prefix `registry_extensions_`. Only sets the
OpenAPI title/description/version. **No `REGISTRY_EXTENSIONS_*` variable is set
anywhere** — in the real process the staff API's own settings
(`REGISTRY_STAFF_PORTAL_API_*`) supply the database, and its `init_db` runs last.

## 5. `connectors/` — the six external systems

| File | Content |
|---|---|
| `base.py` | Abstract classes and frozen result dataclasses: `ProgresConnector` → `ProgresAuthResult(outcome, reference, authenticated_at, is_mock)` — **deliberately no personal fields** (R2); `UrsbConnector`, `NgoBureauConnector` → `ComplianceCheckResult(passed, reference, checked_at, permit_expiry, detail)`; `UgPassConnector` → `SignatureResult`; `AmpConnector`, `NimesConnector` |
| `http.py` | `HttpProgresConnector`, `HttpUrsbConnector`, … — `httpx`, 10 s timeout. ProGres: `POST /v4/authenticate`; on any HTTP error or timeout returns `UNAVAILABLE` (never a silent YES). URSB: `GET /registrations/{no}`. NGO Bureau: `GET /permits/{no}`. UGPass: `POST /sign`, `GET /verify/{sha}` |
| `factory.py` | `get_connector("progres"\|"ursb"\|"ngo_bureau"\|"ugpass"\|"amp"\|"nimes")` reads `REFUGEE_<SYSTEM>_BASE_URL`, falling back to `http://refugee-mock-<system>:8000`. `is_mock(system)` reads `REFUGEE_<SYSTEM>_CONNECTOR` (default `mock`) — it only drives the "MOCK" badges |

The same HTTP class talks to the mock and would talk to the real system; going
live is a URL change (plus credentials the real APIs will need).

Callers: `intake_validation.py` (ProGres, URSB, NGO Bureau), `bulk_import/service.py`
(ProGres), `scripts/demo_seed.py` (all three). Nothing calls UGPass, AMP or NIMES.

## 6. `register_domain/models/` — the tables

| File | Classes | Notes |
|---|---|---|
| `refugee_household.py` | mixin `G2PRefugeeHousehold`; `G2PRegisterRefugeeHousehold`, `…History…`, `G2PIntakeForm…` | `get_search_text_fields` / `get_record_name_fields` use `progres_id`, `settlement`, `zone`. Docstring states R2 |
| `ngo_partner.py` | `G2PNGOPartner` + 3 | The two compliance checks' results, OPM validation, MoU, operating area, contacts |
| `household_member.py` | `G2PHouseholdMember` + 3 | Child of the household via `link_internal_record_id`. **Fictional data only** until consent is settled (reverses D18) |
| `assistance_ledger.py` | `G2PAssistanceLedger` + 3 | **The three constraints** (03 §2.3) are on the register class only — the intake and history tables share the mixin but must accept partial/duplicate drafts |
| `assistance_referral.py` | + 3 | A blocked duplicate attempt as a reviewable record; `detection` = PRECHECK or RACE |
| `self_reliance_survey.py` | + 3 | Survey answers + `self_reliance_index` + `index_formula_version` |
| `id_renewal_request.py` | + 3 | RPCMS flags expiry and books; renewal itself happens in ProGres |
| `enums.py` | `AuthOutcomeEnum` (YES/NO/UNAVAILABLE), `ComplianceStatusEnum`, `ValidationStatusEnum`, `MoUStatusEnum`, `SexEnum`, `RelationshipEnum`, `SyncStatusEnum`, `CaptureModeEnum`, `DetectionEnum`, `ReferralStateEnum`, `AdapterModeEnum`, `RenewalRequestStatusEnum`; Master Data attribute names `ASSISTANCE_TYPE`, `SECTOR` | Values are stored as plain strings |
| `__init__.py` | re-exports all of the above | **The platform `getattr`s from this module**, so every class must be exported here |

## 7. `register_domain/schemas/` — Pydantic shapes

One file per register group (`refugee_household.py`, `ngo_partner.py`,
`household_member.py`, `assistance.py` (ledger + referral),
`survey_and_renewal.py`). Each defines `G2PSchema<M>` (the fields) and
`G2PRegisterSchema<M>`, `G2PRegisterHistorySchema<M>`, `G2PIntakeFormSchema<M>`.
The platform resolves **`G2PRegisterSchema<M>`** by name to serialise records;
the other two mirror farmer-registry's layout. Re-exported from `schemas/__init__.py`.

## 8. `register_domain/services/` — the behaviour

### 8.1 `domain_services.py` — the platform's hooks into each register

The platform calls these hooks on `G2PRegisterDomainService<M>` (resolved by
name, see §2). Every RPCMS register has one, **because a missing class makes
approving a change request on that register fail**.

| Hook | Called by (process) | When |
|---|---|---|
| `validate_domain_attributes(records)` | staff API | Every section save, intake **and** change request. Raising `G2PRegistryException` shows the message and saves nothing |
| `validate_intake_submission(submission, session)` | staff API (`validate_submission_for_approval`) | Before approval: sees all sections at once |
| `post_ingest(register_id, row, session)` | **celery worker** (`intake_form_register_ingest_worker.py`) | After an approved submission is written to the register |
| `pre_approve` / `post_approve(change_request, session)` | staff API (`g2p_register_change_request_service.py`) | Around applying an approved change request |
| `construct_record_name` / `construct_search_text` | both | Builds `record_name` / `search_text` from `name_keys` / `search_keys` |

What each RPCMS service does:

| Class | `validate_domain_attributes` | Other hooks |
|---|---|---|
| `G2PRegisterDomainServiceNGOPartner` | **Operating area down to the zone** (`require_full_address`, 8 Dec 2026); **and a zone of its own** (`require_own_zone`, 10 Dec 2026): refused if another ACTIVE, non-REJECTED partner already works in that zone (`zone_holders`) — the partner's own row, matched by `internal_record_id` or `functional_record_id`, is not a rival, so an edit that keeps the zone passes; names match `NAME_RE`, email valid, org name ≥ 3 chars; (MoU paused 25 Nov 2026 — the section is on no form, so this is unreachable but kept) if `mou_sign_requested`: the live partner must exist, be `VALIDATED` and not already `SIGNED` | **`post_ingest`**: `compliance_status == COMPLIANT` ⇒ `validation_status = VALIDATED`, else `REJECTED` with a note (**the checks decide, not the click**). **`pre_approve`**: drops `PARTNER_CR_SERVER_OWNED` fields from the change payload. **`post_approve`**: if `mou_sign_requested`, stamps `mou_status = SIGNED`, signer, time, `OPM/DoR/<ref>/<year>` reference, one-year validity |
| `G2PRegisterDomainServiceRefugeeHousehold` | **Location down to the zone** (`require_full_address`, 8 Dec 2026); then **`check_enrolments_still_fit`** (8 Dec 2026): for every ACTIVE enrolment of the record's `internal_record_id`, `check_programme(..., running_only=True)` — so a change request that moves a household out of a running programme's target area is refused with *"Withdraw it from … on the Assign households screen first"*; ended, inactive or unknown programmes are skipped | **`check_programme`**: programme exists in PBMS with `target_registry = 'refugee_household'`, is `ACTIVE`, not past `rpcms_end_date`; location inside the programme's target area (recursive walk up `g2p_refugee_location`). **No partner check** since 8 Dec 2026 — the partners serving a household follow from its zone. `check_programme` is called by `check_enrolments_still_fit` and by the Assign households screen — a household is registered with no programme (the form's programme field and its merged check were removed on 11 Dec 2026). **`post_ingest`**: `recompute_composition` |
| `G2PRegisterDomainServiceHouseholdMember` | Name, sex, age 0–120, relationship valid; **exactly one HEAD**; same name+age+sex twice is refused | **`post_ingest`**: `recompute_composition` of the parent |
| Ledger, Referral, Survey, Renewal | none (base class) | record name / search text only |

Module-level helpers used elsewhere:

* `_pbms_rows(sql, *args)` — opens an **asyncpg** connection to
  `REFUGEE_PBMS_DB_DSN` per call (5 s timeout). PBMS unreachable ⇒ the save fails
  with "PBMS cannot be reached…".
* `_registry_rows(sql, params)` — runs SQL on the registry's own engine.
* `partner_blockers(p)` — the reasons a partner may not operate (not VALIDATED,
  not COMPLIANT, permit expired; MoU not SIGNED only while `MOU_REQUIRED`, which
  is `False` since 25 Nov 2026). Where it may operate is a separate rule, in the
  assignment service (`_partner_area`). **The same rule exists in
  PBMS** (`rpcms_db.partner_blockers`) for the link gate.
* `recompute_composition(household_id, session)` — counts ACTIVE members into
  `household_size`, `number_of_children` (< 18), female, male and
  `number_of_elderly_members` (`ELDERLY_AGE` = 60 or over, 8 Dec 2026); copies
  `progres_id` onto each member. Leaves counts alone if there are no members.
* `NAME_RE`, `SEXES`, `RELATIONSHIPS` — also imported by `bulk_import/contract.py`
  so the CSV cannot drift from the form.

### 8.2 `intake_validation.py` — `G2PRefugeeIntakeFormDataService` (the override)

Subclass of the platform's `G2PIntakeFormDataService`. Overrides one method:

```
save_intake_form_submission_with_session(submission_id, section_id, section_payload,
                                         section_register_id, form_id, register_id, …)
  ├─ mnemonic == "RefugeeHousehold"  → _verify_households(payload, submission_id)
  ├─ mnemonic == "NGOPartner"        → _verify_partners(payload, submission_id)
  └─ super().save_intake_form_submission_with_session(...)   # the platform stores it
```

`_verify_households`, per record:
1. Drop client values for `HOUSEHOLD_SERVER_OWNED` (`last_auth_*`, derived geo).
2. `_derive_location` — flatten `geo_code_hierarchy_json` into
   `region/district/settlement/zone` (`GeoDerivationService.flatten`).
3. `_check_composition` — counts fit inside the household size.
4. **The household's reference** (since 8 Dec 2026): `functional_record_id =
   HH-<year>-<number>` from the Postgres sequence `rpcms_household_number_seq`
   (`household_ids.py`), issued once per submission - a later section save
   reuses the number already on the submission's intake row. `progres_id` and
   `functional_record_id` are both in `HOUSEHOLD_SERVER_OWNED`: nothing a
   client posts for them is kept. `progres_id` is the **head's**, taken from
   the submission's members if they were saved first.

`_verify_members`, per member (the members section, register `HouseholdMember`,
since 8 Dec 2026): drop `MEMBER_SERVER_OWNED`; upper-case
`individual_progres_id`; refuse it if already a member anywhere, or the
`progres_id` of a household registered before members had IDs
(`_already_used`, twice); **`get_connector("progres").authenticate(...)`** —
unreachable ⇒ refuse ("needs a connection"), not YES ⇒ refuse, naming the
person. Store only `last_auth_outcome/_reference/_at` on the member row. A
member already answered YES with the same ID on this submission is not asked
again (the table is saved whole at each row added). The head's ID is written
onto the household's intake row (`progres_id`) and onto every member
(`household_progres_id`). A member with no ID is refused by
`G2PRegisterDomainServiceHouseholdMember.validate_domain_attributes`, by name.

`_verify_partners`, per record: drop `PARTNER_SERVER_OWNED`; derive the operating
area; refuse a duplicate URSB number; call **URSB** and **NGO Bureau**
(unreachable is logged, not fatal); set `functional_record_id = PRT-<last 6 URSB
digits>`; derive `compliance_status` (`_compliance`: NOT_CHECKED / NON_COMPLIANT /
EXPIRED / COMPLIANT).

**The asymmetry is deliberate:** a refugee ID that does not authenticate is
refused (the person cannot be served); a partner that fails compliance is saved
and later REJECTED (OPM wants that record).

**Why here and not the platform's registrant authentication:** that model is
OIDC/eKYC-shaped and pulls profile claims; ProGres returns none (R2). See the
module docstring.

### 8.3 The other services

| File | Class | Status |
|---|---|---|
| `geo_derivation.py` | `GeoDerivationService.flatten(json)`; `LEVEL_TO_COLUMN` | **Used** by the intake override and by the bulk import's location chains |
| `full_address.py` (8 Dec 2026) | `LEVELS`, `FULL_LEVEL = "zone"`, `EXAMPLE`, `SHAPE`; `lowest`, `is_full`, `problem` (the officer-facing message: no address / unknown / could not be checked / *"stops at the settlement (Bidibidi)"*); `hierarchy_for` (the widget's chain if it ends at the code, else the platform's `G2PGeoHierarchyService`); `require_full_address(record, what)` | **The full-address rule**: a household's location and a partner's operating area must reach the zone. Called by both domain services' `validate_domain_attributes`; its helpers by the assignment service and the bulk import |
| `self_reliance_score.py` | `SelfRelianceScoreService`; `FORMULA_VERSION = "placeholder-v0"`; `WEIGHTS` | **Registered, never called.** The formula is an invented placeholder |

### 8.4 `register_domain/id_generator/` — `G2PIdGeneratorService`

Gives a prefix per register (`PRT-`, `DST-`, `REF-`, `SR-`, `REQ-`, none for
households). **Effectively dormant:** every register has
`functional_id_generation_required = FALSE`, because the platform's external
id-generator only knows `individual`/`household` and answered 404, leaving
`TEMP-<uuid>` references. IDs are instead set in `intake_validation.py`.

## 9. `meta_data/` and `awe_meta_data/` — the SQL that defines the screens

### 9.1 `meta_data/register-metadata/` (applied to `refugee_registry` by `run.sh seed`)

| File | Written by | Defines |
|---|---|---|
| `g2p_register_definitions.sql` | **hand** | The 7 registers: id, mnemonic, rank, parent (`master_register_id`), `register_purpose` REGISTER/TABLE, flags |
| `g2p_register_sections.sql` | generator | Each section's fields and widget layout (`section_ui_schema` JSON) |
| `g2p_register_schemas.sql` | generator | Search-result columns and filters |
| `g2p_register_ui_tabs.sql`, `…_ui_tab_sections.sql` | generator | How a **saved record** is laid out |
| `g2p_intake_form_definitions.sql` | generator | The two forms: `refugee_ngo_partner_intake` ("Register an NGO partner"), `refugee_household_intake_form` ("Register a refugee household") |
| `g2p_intake_form_ui_tabs.sql`, `…_ui_tab_sections.sql` | generator | Which sections each **form** shows, in order. Deletes `VIEW_ONLY` sections from forms |
| `g2p_registry_languages.sql` | generator | English labels for every key we introduced |

**Generator:** `refugee-registry/scripts/generate_register_metadata.py`. Edit
its `SECTIONS`, `TABS`, `FORMS`, `SEARCH`, `TRANSLATIONS`, run it, then
`./run.sh seed`. Do **not** hand-edit the eight generated files.

The household form's sections, in order: `hh_location` (geo-hierarchy widget)
and `hh_members` (a table widget whose section belongs to the **HouseholdMember**
register; columns name, **ID** = `individual_progres_id`, sex, age,
relationship). **VIEW_ONLY** - on the saved record, never on the form:
`hh_identity` (since 8 Dec 2026: Household ID `functional_record_id`, Head's ID
`progres_id`, the head's ProGres answer, all read-only, because none is typed),
`hh_programme` (*Programmes* — the read-only `programmes` copy of its ACTIVE enrolments, set on the Assign households screen — and *Registered by* — who registered it, which decides nothing) and
`hh_composition` (its counts only exist after ingest).

### 9.2 `meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql`

Four rows mapping **(register, form) → AWE `policy_key`**. Without a row,
finalizing a submission has no policy to route to. Applied to `refugee_registry`.

### 9.3 `awe_meta_data/10_…, 20_…, 30_….sql` — applied to the **`awe`** database

Policies → one "OPM review" stage each → approver `admin`. Seeding these into
the registry DB by mistake "succeeds" and does nothing.

## 10. `bulk_import/` — CSV household import

**There is no column list.** A partner's own spreadsheet is uploaded as it is;
its columns are matched to the form's fields, and the *schema* the rows are
judged against is the intake form itself.

| File | Content |
|---|---|
| **`fields.py`** | **What a column can be mapped ONTO**, derived from `g2p_register_sections.section_ui_schema` — the same JSON the staff form renders. Each widget becomes an `ImportField` (id, label, required, kind, options, pattern + its message, lengths, help). **Excluded:** `widget-readonly` (server-owned), `ASSIGNED_LATER`, and VIEW_ONLY sections (never on the form). A `table` widget expands into per-member fields; a `geo-hierarchy` widget becomes the single `location_code`. `GROUP_BY` declares the one thing a form cannot say — which field groups lines into a record |
| `contract.py` | **Pure** (no DB, no network). `read_any_csv` (shape only) → `suggest_mapping` (scores every field × column: own name/label 100, a `SYNONYMS` entry — what partners actually call it, e.g. *Gender*, *Full name*, *ProGres No*, *Relation* — 90, shared words up to 60; surest pairs first, one column per field, below 30 left blank) → `check_mapping` → `apply_mapping` / `check_values` (driven by the field specs) → `group_records` (keyed by `group_key`: the household column trimmed and upper-cased, so `hh-1` and `HH-1` are one household; since 10 Dec 2026 it is a free label such as `HH-1`, never looked up as a person). `EXTRA_RULES` holds what the form schema does not declare (the name pattern, the age range), imported from the domain service the form itself validates with. `ASSIGNED_LATER` (the programme and the partner — never in a file, and since 24 Nov 2026 not part of the import at all), `Issue`, `RecordDraft`, `template_csv(fields)` |
| `models.py` | The three staging tables plus `g2p_rpcms_import_mappings` (03 §2.6); `BatchState` (`UNMAPPED` → `STAGED` → …; the old `MAPPED` is gone), `HouseholdState` |
| `service.py` | `RpcmsBulkImportService`: `form_fields`, `template`, `stage` (shape only), `columns`, `apply_columns`, `_saved_mapping`/`_remember_mapping`/`mappings`, `_reference_checks`, `_location_chains`, `authenticate`, `_awe_bearer`, `approval_workflow_note`, `submit`, `_submit_one`, **`_approval_rows`/`approve`** (approve the batch's submissions from the import screen, through the platform's own AWE proxy service — 25 Nov 2026), `_recount`, `summary`, `households`, `members`, `batches`, `discard`. `HOUSEHOLD_SECTIONS` is `hh_location` only — **not** `hh_programme`, and since 8 Dec 2026 not `hh_identity` (the hook issues the household's ID) |
| `controller.py` | `RpcmsHouseholdImportController`, prefix `/rpcms-household-import`, every route `@require_permissions({"intakeSubmission:edit"})`; `_or_error` maps LookupError→404, ValueError→409, ConnectionError→503 |
| `__init__.py` | re-exports |

Execution trace: **05 Trace F**.

## 10b. `assignment/` — which programmes a household is in, and who serves it

Two decisions the import used to make for a whole file, moved onto the
**register**. Since 8 Dec 2026 a household may be **enrolled in several
programmes** — never two of the same benefit type whose dates overlap — and
**withdrawn** from one with a reason. See 05 Trace G for the execution path,
the location rule and the double-benefit rule.

| File | Content |
|---|---|
| `models.py` | `G2PRpcmsProgrammeEnrolment` → `g2p_rpcms_programme_enrolments` (03 §2.7: one row per household per programme, `EnrolmentStatus` `ACTIVE`/`WITHDRAWN`, partial unique index on ACTIVE) — **the answer** to "which programmes". `G2PRpcmsAssignment` → `g2p_rpcms_assignments` and `AssignmentKind` (`PARTNER` — old rows only — and `PROGRAMME`) — **the trail**. "Who serves it" is computed, never stored. Not the platform's register history, because a history row belongs to a change request and inventing one would put a fabricated approval in the audit trail |
| `service.py` | Module helpers `zone_of`, `stops_at`, `serving(zone, linked, partners)` (**who serves a household: the programme's linked partners in its zone**), `NO_PARTNER`; and for the double-benefit rule `overlaps(a, b)` (date ranges, an open end runs forever), `benefit_clash(code, terms, held)` (the first held programme with the same `rpcms_benefit_type` and overlapping dates, in words, or None). `RpcmsAssignmentService`: `partners`, `locations`, `programmes` (active refugee programmes with benefit type and label, dates, target area, linked partners), `_programme_terms` (benefit and dates of **every** refugee programme, running or not; PBMS down ⇒ `AssignmentError`, never a guess), `_enrolled(ids)`, `overview` (adds `enrolments`), `households` (`programme_state` = `none` / a code; `for_programme` drops households already in it or outside its target area and counts them; each row carries `programmes`, `clash`, `serving_partners`, `number_of_elderly_members`), `assign_programme` → `_enrol` (per-household reasons: not in the register, record status, address, target area, *already enrolled in …*, the clash; adds the enrolment, refreshes `household.programmes`, writes a trail row), `withdraw_programme(code, ids, reason, withdrawn_by)` (reason ≥ 3 characters; marks WITHDRAWN with who/when/why, refreshes `programmes`, trail row `code → None` with the reason as `note`; the programme need not be running), `history` (with `action` ENROL/WITHDRAW and `note`). `AssignmentError` carries words an officer can act on |
| `controller.py` | `RpcmsAssignmentController`, prefix `/rpcms-assignment`: `overview`, `partners`, `locations`, `households`, `programmes`, `history`, **`POST assign-programme`** `{programme_code, household_ids}`, **`POST withdraw-programme`** `{programme_code, household_ids, reason}`. Reads `@require_permissions({"register:view"})`, writes `{"register:view", "changeRequest:create"}` — there is no `register:edit` in the platform, and the middleware requires **all** listed permissions (`issubset`). `_or_error`: AssignmentError/ValueError→400, LookupError→404, ConnectionError→503 |
| `__init__.py` | re-exports, including `EnrolmentStatus` and `G2PRpcmsProgrammeEnrolment` |

## 10c. `partner_correction/` — correct and resubmit a rejected partner (22 Dec 2026)

AWE offers approve, reject and abstain, never "send back", so a partner
registration rejected for a wrong URSB or NGO Bureau number stayed REJECTED and
never reached the register. This starts a **new draft** with what the partner
typed copied over; the rejected submission is not changed.

| File | Content |
|---|---|
| `models.py` | `G2PRpcmsPartnerCorrection` → `g2p_rpcms_partner_corrections` (`rejected_submission_id`, `new_submission_id`, `created_by`, `created_at`): which rejected submission each draft corrects. In reset-demo's `RPCMS_IMPORT` |
| `service.py` | `SECTION_FIELDS` (organisation: name, country director, sectors, contact person and email; registration: URSB and NGO Bureau numbers; operating area: the geo pick) — **never** a `PARTNER_SERVER_OWNED` field (checked at import). `correction_records(row, internal_id)`, `refusal(submission)` (partner form, FINAL and REJECTED only), `open_correction(links)` (a PENDING one is reused; an APPROVED one ends it with `CorrectionError`). `RpcmsPartnerCorrectionService.correct(submission_id, created_by)`: creates the draft through the platform's intake service and saves the sections under one new `internal_record_id` — so the URSB and NGO Bureau checks run again — **never finalizes** it, deletes it again if a save fails, records the link; returns `{submission_id, application_reference, reused, corrects}`. Attachments are not copied |
| `controller.py` | `RpcmsPartnerCorrectionController`, prefix `/rpcms-partner-correction`: **`POST /{submission_id}`**, `@require_permissions({"intakeSubmission:edit"})` (as the import). CorrectionError→400, LookupError→404, anything else (a check service down)→503 |

## 11. Who imports whom, inside the package

```
app.py
 ├─ config.py
 ├─ register_domain.models            (all 21 classes, for migrate)
 ├─ register_domain.services          (override + two registered services)
 ├─ bulk_import                       (service, controller, staging models)
 └─ assignment                        (service, controller, enrolments + trail tables)

register_domain.services.intake_validation
 ├─ connectors.factory → connectors.http → connectors.base
 ├─ register_domain.models.enums
 ├─ register_domain.services.geo_derivation
 └─ register_domain.services.domain_services  (check_programme, lazily)

register_domain.services.domain_services
 ├─ register_domain.services.full_address  (require_full_address)
 └─ register_domain.models             (lazily, inside hooks)

register_domain.services.full_address
 └─ the platform's G2PGeoHierarchyService (lazily, only when the widget's chain does not end at the code)

bulk_import.service
 ├─ bulk_import.contract → register_domain.services.domain_services (NAME_RE, SEXES, RELATIONSHIPS)
 ├─ bulk_import.models
 ├─ connectors.factory
 └─ register_domain.services.domain_services (_pbms_rows, _registry_rows)

assignment.service
 ├─ assignment.models
 ├─ register_domain.models             (lazily, inside the write)
 ├─ register_domain.services.full_address  (is_full, lowest, SHAPE)
 └─ register_domain.services.domain_services (_pbms_rows, _registry_rows, partner_blockers)
```

Inbound from outside the package: the **platform** (by name, §2) and
`scripts/demo_seed.py`, `scripts/reset_demo.py`, `scripts/bulk_import.py`,
`scripts/assignment.py`.
