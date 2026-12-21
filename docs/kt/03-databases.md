# 03 — Databases

## 1. Two Postgres servers, eight databases that matter

| Server (container) | Host port | Database | Owner role | Who uses it |
|---|---|---|---|---|
| `func-gate-rp-postgres-1` | 15432 | **`refugee_registry`** | `registry_user` | The RPCMS registry: our staff API, partner API, celery worker + beat. **Read** by PBMS (Odoo addon + celery worker) |
| | | **`master_data`** | `master_data_user` | Locations and code lists. Seeded by `run.sh`; **written** by PBMS (programme/partner lists); read by the UI via `master-data-api` |
| | | **`awe`** | `awe_user` | The approval engine's policies, requests and tasks |
| | | `keycloak` | `keycloak_user` | Users and roles (`admin/admin`, realm `staff`) |
| | | `iam_service` | `iam_service_user` | IAM sessions and permission mapping |
| | | `registry` | `registry_user` | The platform's **reference** registry. Its API is stopped. **Not RPCMS** — do not confuse with `refugee_registry` |
| | | `partner_management`, `consent_manager`, `registry_idgenerator` | their own users | Platform services RPCMS does not use |
| `refugee-pbms-postgres` | 15433 | **`pbms`** | `pbms_user` | Odoo — every PBMS model, including our `g2p_refugee_*` tables |
| | | **`pbms_bgtask`** | `pbms_user` | PBMS's background worker: per-household eligibility and entitlement output |

Open a shell on either:

```bash
docker exec -it func-gate-rp-postgres-1 psql -U postgres -d refugee_registry
docker exec -it refugee-pbms-postgres   psql -U postgres -d pbms
```

### 1.1 Which tables each step writes

The demo steps (`refugee-registry/docs/DEMO_GUIDE.md`) in order. The traces
in 05 (registry) and 07 (PBMS) show the code path behind each row.

| Step | System | Tables that get rows |
|---|---|---|
| **0** Donor commitment (AMP) | PBMS | `g2p_amp_record` |
| **1** Create a programme | PBMS | `g2p_program_definition`, `g2p_refugee_eligibility_rule`, `g2p_refugee_program_location_rel`. Generated from them (`_rpcms_provision`): `g2p_eligibility_rule_definition`, `g2p_benefit_codes`, `g2p_program_benefit_codes`, `g2p_entitlement_rule_definition`, `g2p_workflow_stage_definition`. `master_data`: `g2p_attribute_values` (the `RPCMS_PROGRAMME` list) |
| **2** Register a partner | Registry | `g2p_intake_form_submissions`, `g2p_intake_form_ngo_partners`. On submit, `awe`: `approval_request`, `approval_task` |
| **3** OPM approves it | AWE → Registry | `awe`: `approval_decision`, `approval_event`. Then the ingest writes `g2p_register_ngo_partners` and `g2p_register_history_ngo_partners` |
| **4** Sign the MoU (paused) | Registry | `g2p_register_change_requests` / `_payloads` and the approval rows; on approval the partner row is updated and a history row added |
| **5** Link a partner to a programme | PBMS | `g2p_agency` (the partner, projected from the registry), `g2p_agency_program_benefit_codes` (the link). `master_data`: `g2p_attribute_values` (the `RPCMS_PARTNER` list) |
| **6** Register a household (form) | Registry | `g2p_intake_form_submissions`, `g2p_intake_form_refugee_households`, `g2p_intake_form_household_members`, approval rows. After approval: `g2p_register_refugee_households`, `g2p_register_household_members` and their `_history_` tables |
| **6** (CSV import) | Registry | `g2p_rpcms_import_batches`, `g2p_rpcms_import_households`, `g2p_rpcms_import_members`, `g2p_rpcms_import_mappings`; then the same path as the form, one submission per household |
| **6b** Enrol in a programme | Registry | `g2p_rpcms_programme_enrolments`, `g2p_rpcms_assignments` (the trail); `programmes` on the household row is rewritten |
| **7** Enrolment list (PBMS checks eligibility) | PBMS | `g2p_enrollment_cycle`, `g2p_beneficiary_list`. Worker, in `pbms_bgtask`: `beneficiary_list_details`, `beneficiary_list_summary_household`. Then `g2p_refugee_eligibility_result`, one row per household |
| **7b** Approve it (Approvals) | PBMS | `g2p_beneficiary_list` (status), `g2p_workflow_pending_stage`, `g2p_workflow_stage_history` (who approved, when, why) |
| **8–9** Cycle and entitlements | PBMS | `g2p_disbursement_cycle`, `g2p_beneficiary_list`, `pbms_bgtask.beneficiary_list_details`. Then `g2p_refugee_entitlement` (one per household), `g2p_refugee_household_member` (its members at that moment) and `g2p_refugee_distribution` (one line per person who receives the aid) |
| **10** Verify (eSignet) | PBMS | `g2p_beneficiary_auth_transaction`, one row per attempt, passed or failed. A pass is written onto the `g2p_refugee_distribution` line |
| **10** Mark distributed | PBMS | `g2p_refugee_distribution` (distributed, who collected, receipt number from `ir_sequence`); the transaction is marked used. **Nothing in the registry**: the assistance ledger is retired (17 Dec 2026); the programme's *delivered* figure is summed from these lines |

---

## 2. `refugee_registry` — the registry

### 2.1 The three-table pattern (understand this first)

Every register is **three tables with the same business columns**:

| Table | Python class | Holds | Primary key |
|---|---|---|---|
| `g2p_register_<name>` | `G2PRegister<Mnemonic>` | The **live record** — one row per household / partner / … | `internal_record_id` (uuid) |
| `g2p_register_history_<name>` | `G2PRegisterHistory<Mnemonic>` | One row per **approved change**, for audit | `history_record_id` |
| `g2p_intake_form_<name>` | `G2PIntakeForm<Mnemonic>` | **Draft and pending** data typed into an intake form, before approval | `submission_id` (+ `internal_record_id`) |

The business columns are declared once, on a plain mixin class (e.g.
`G2PRefugeeHousehold` in `models/refugee_household.py`), and each of the three
classes inherits it alongside a platform base class:

```
G2PRegisterRefugeeHousehold        (G2PRegister,        G2PGeo,        G2PRefugeeHousehold)
G2PRegisterHistoryRefugeeHousehold (G2PRegisterHistory, G2PGeoHistory, G2PRefugeeHousehold)
G2PIntakeFormRefugeeHousehold      (G2PIntakeForm, G2PRegister, G2PGeo, G2PRefugeeHousehold)
```

**Columns every register row gets from the platform** (`G2PRegister`, in
`refs/registry-platform/core/.../models/g2p_register.py`):

| Column | Meaning in RPCMS |
|---|---|
| `internal_record_id` | uuid primary key. What every link points at |
| `functional_record_id` | **UNIQUE.** The human reference. For a household **it is the ProGres ID**; for a partner `PRT-<last 6 URSB digits>` |
| `link_internal_record_id` | **Parent link.** A member row's points at its household's `internal_record_id` |
| `record_name`, `search_text` | Built by our domain service (04 §domain_services) |
| `record_status` | `ACTIVE` / … |
| `created_by/_at`, `last_approved_by/_at` | Audit stamps |

`G2PGeo` adds `geo_lowest_level_value_id` (**the authoritative location: a Master
Data code** such as `UG-WN-YUM-BDB-Z1`), `geo_code_hierarchy_json` (the parent
chain), and latitude/longitude/address fields.

`G2PIntakeForm` adds `submission_id` — which links the draft row to
`g2p_intake_form_submissions`.

### 2.2 The seven RPCMS registers (21 tables)

Register IDs are fixed uuids; they appear in several SQL files, so do not change them.

| Mnemonic | register_id | Kind | Parent | Intake form? | Key business columns |
|---|---|---|---|---|---|
| `RefugeeHousehold` | `b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90` | REGISTER | — | **yes** `refugee_household_intake_form` | `progres_id`, `household_size`, `number_of_children/_female_members/_male_members/_elderly_members` (aged 60+, since 8 Dec 2026)`/_adult_members` (18+, since 10 Dec 2026), `region/district/settlement/zone` (derived), `programmes` (read-only copy of the ACTIVE enrolments, §2.7), `registered_by_partner`, `last_auth_outcome/_reference/_at` |
| `NGOPartner` | `c2a1b3d5-6e47-4f82-8b19-3d8f6e2a4b01` | REGISTER | — | **yes** `refugee_ngo_partner_intake` | `organisation_name`, `ursb_*`, `ngo_bureau_*`, `permit_expiry_date`, `compliance_status`, `validation_status`, `mou_*`, `operating_*`, `sectors`, contacts |
| `AssistanceLedger` (**retired 17 Dec 2026**: definition deleted, table kept dormant) | `d3b2c4e6-7f58-4093-9c2a-4e907f3b5c12` | REGISTER | — | no | `household_progres_id`, `assistance_type`, `cycle_code`, `partner_functional_id`, `value_ugx`, `handover_at`, `client_event_uuid`, `capture_mode`, `sync_status` |
| `AssistanceReferral` (**retired 17 Dec 2026**, as above) | `a6e5f719-a28b-4306-be5d-71239c6e8f45` | TABLE | ledger | no | the attempted key, `conflicting_ledger_record_id`, `detection` (PRECHECK/RACE), `value_ugx_avoided`, `state` |
| `SelfRelianceSurvey` | `e4c3d5f7-8069-41a4-ad3b-5f018a4c6d23` | TABLE | household | no | `survey_round`, answers, `self_reliance_index`, `index_formula_version` |
| `IdRenewalRequest` | `f5d4e608-917a-42b5-be4c-60129b5d7e34` | TABLE | household | no | `status`, `flagged_at`, `appointment_*`, `closed_*` |
| `HouseholdMember` | `0a7c9e21-3b4d-4f60-8e15-2d6b8f9a1c47` | TABLE | household | via the household form | `member_name`, `sex`, `age`, `relationship_to_head`, `household_progres_id` |

Table names: `g2p_register_refugee_households`, `g2p_register_ngo_partners`,
`g2p_register_assistance_ledger`, `g2p_register_assistance_referrals`,
`g2p_register_self_reliance_surveys`, `g2p_register_id_renewal_requests`,
`g2p_register_household_members` — each with its `_history_` and `_intake_form_`
twin.

**Only two registers have an intake form**, so only households (with members)
and partners can be created from the UI. The other four have tables, models and
services but no screen that creates rows.

### 2.3 The constraints that carry business rules

On `g2p_register_assistance_ledger` only (`models/assistance_ledger.py`). The ledger
is retired (17 Dec 2026) and nothing writes it; the constraints stay with the
dormant table:

| Constraint | Rule |
|---|---|
| `ck_refugee_assistance_duplicate_key_complete` | `household_progres_id`, `assistance_type`, `cycle_code` all NOT NULL (a NULL would silently defeat the UNIQUE below) |
| `uq_refugee_assistance_household_type_cycle` | **The national duplicate rule (R3)** |
| `uq_refugee_assistance_client_event_uuid` | Idempotency: a re-synced offline handover collides here and is a retry, not a duplicate |

Everything else is enforced in Python at save time (04 §services). The
platform's own UNIQUE on `functional_record_id` is what ultimately stops a
ProGres ID or partner being registered twice.

### 2.4 Platform workflow tables RPCMS relies on

| Table | What a row is | Columns to watch when debugging |
|---|---|---|
| `g2p_intake_form_submissions` | One form submission | `draft_status` (DRAFT/FINAL), `approval_status` (PENDING/APPROVED/REJECTED), `awe_request_id` (**NULL on a FINAL submission = no approval task exists**), `register_ingest_process_status` (PENDING → PROCESSING → COMPLETED), `register_ingest_process_last_error_code`, `created_by` |
| `g2p_register_change_requests` / `_payloads` | An edit to a live record (e.g. MoU signing) | approval state, `change_payload` (JSON) |
| `awe_req_events` | Log of AWE callbacks received | |
| `g2p_registry_awe_policy_configurations` | **Which AWE policy a form/register uses** | `policy_key`, `register_id`, `intake_form_id` |
| `g2p_registry_import_file_configurations` | Rows that populate the platform's *Import from file* | **Empty on purpose** (09) |

### 2.5 Metadata tables (written by `run.sh seed`)

`g2p_register_definitions`, `g2p_register_sections` (+ `section_ui_schema` JSON:
the form layout), `g2p_register_schemas` (search columns), `g2p_register_ui_tabs`,
`g2p_register_ui_tab_sections`, `g2p_intake_form_definitions`,
`g2p_intake_form_ui_tabs`, `g2p_intake_form_ui_tab_sections`, `registry_languages`
(our labels). Source: `refugee-extension/src/openg2p_registry_refugee_extension/meta_data/register-metadata/*.sql` (04 §meta_data).

### 2.6 Bulk-import staging tables (ours, not registers)

| Table | One row per | Key columns |
|---|---|---|
| `g2p_rpcms_import_batches` | uploaded file | `state`, `file_errors`, **`raw_csv`** (the file as it arrived, so a mapping can be corrected and re-applied), **`headers`**, **`column_mapping`**, `mapped_columns_by/_at`, derived counters |
| `g2p_rpcms_import_households` | household in the file | `first_line`, `progres_id`, `location_code`, `geo_hierarchy`, `state`, `errors`, `progres_outcome/_reference/_at`, `submission_id`, `submit_error` |
| `g2p_rpcms_import_members` | line of the file | `line_number`, the raw cells, `valid`, `errors` |
| `g2p_rpcms_import_mappings` | a confirmed column mapping | `form_id`, **`header_digest`** (UNIQUE with `form_id`), `headers`, `mapping`, `times_used`, `last_used_at`. Keyed on the header row rather than a partner, because at upload time nobody has said which partner the file is for |

Discarding a batch never touches the registry. See 05 Trace F.

### 2.6a Retired columns (dropped 11 Dec 2026)

`create_migrate` only ever adds columns, so retired ones used to linger empty.
On 11 Dec 2026 they were dropped. The staff API's startup does it
(`app.py`, `RETIRED_COLUMNS` / `_drop_retired_columns`, `DROP COLUMN IF EXISTS`),
so an older database is brought into line on its next start:

| Table | Dropped | Why |
|---|---|---|
| `g2p_register_refugee_households` and its `_history_` / `_intake_form_` twins | `programme_code` | Superseded by enrolments (§2.7). Startup first copies any value into an enrolment, then drops it |
| same | `village` | Master Data has no village level (the seed deletes it), so it was never filled |
| same | `id_expiry_date` | Paused 25 Nov 2026. It comes back with the ID renewal flow, which has its own `id_expiry_date` on `g2p_register_id_renewal_requests` |
| `g2p_rpcms_import_batches` | `programme_code`, `registered_by_partner`, `mapped_by`, `mapped_at` | Left the model on 24 Nov 2026 |
| `g2p_rpcms_import_households` | `programme_code`, `registered_by_partner`, `id_expiry_date` | Same |

The empty columns that remain on a register (`latitude`, `longitude`,
`altitude`, `plus_code`, `address_line_1/2`, `postal_code`, `country_code`,
`link_foundational_id`, `record_image_document_id`, `record_status_reason`) come
from the platform's `G2PRegister` / `G2PGeo` base classes in `refs/` and are
mapped by PBMS's registry adapters. They stay: removing them means forking the
platform.

### 2.7 Programme enrolments and the assignment trail (ours, not registers)

| Table | One row per | Key columns |
|---|---|---|
| `g2p_rpcms_programme_enrolments` (since 8 Dec 2026) | **household per programme** | `enrolment_id`, `internal_record_id`, `progres_id`, `programme_code`, `status` (`ACTIVE` / `WITHDRAWN`), `enrolled_by/_at`, `withdrawn_by/_at`, `withdrawn_reason`. **`ux_rpcms_enrolment_active`**: UNIQUE `(internal_record_id, programme_code) WHERE status = 'ACTIVE'` — one live enrolment per pair, while withdrawn ones stay beside it as history. Index `ix_rpcms_enrolment_programme_status` serves PBMS's "households in programme X" |
| `g2p_rpcms_assignments` | **change**, not per household | `internal_record_id`, `progres_id`, `kind` (`PROGRAMME`; `PARTNER` rows only from before 8 Dec 2026), `previous_value`, `new_value` (enrol: `None → code`; withdraw: `code → None`), `note` (the withdrawal reason), `partner_ref` (since 8 Dec 2026: the partners serving it at that moment, joined, or empty), `location_code/_name` (copied at the time — the target-area check was made against *that*), `assigned_by`, `assigned_at` |

The enrolments table is the **answer** to "which programmes is this household
in". A household may have several ACTIVE rows — never two whose programmes
have the same benefit type and overlapping dates; that rule needs PBMS's terms,
so it is enforced by the assignment service (05 Trace G), not by a constraint.
One column on `g2p_register_refugee_households` sits beside it:
**`programmes`**, a read-only, comma-joined copy of the ACTIVE codes, kept by
the assignment service, for the record screen and the list's search. Never the
source of truth. (The old one-programme column, `programme_code`, was copied
into enrolments at startup and dropped on 11 Dec 2026 — §2.6a.)

"Who serves it" is **not stored anywhere** (8 Dec 2026): it is worked out on
every read from each programme's partner links in PBMS and the household's
zone. `registered_by_partner` only records who registered it. The trail is not
the platform's register history, because a history row belongs to a change
request (`G2PRegisterHistoryService._create_history_record` — every row carries
`change_request_id`, `tab_id`, `section_id`), and inventing one would put a
fabricated approval in the register's audit trail. See 05 Trace G.

### 2.8 Platform tables RPCMS does not use

`import_file_process_*`, `incoming_*`, `outgoing_*`, `dedup_*`,
`deduplication_*`, `g2p_*score*`, `g2p_registrant_authentication*`,
`data_models`, `g2p_input_mechanisms`, `registry_theme*`. They exist because the
platform creates them; they are empty or irrelevant here.

---

## 3. `master_data`

| Table | Content | Written by |
|---|---|---|
| `g2p_geo_levels` | `region` > `district` > `settlement` > `zone` | `seed/master_data.sql` |
| `g2p_geo_level_values` | The places. `level_value_id` = **code** (e.g. `UG-WN-YUM-BDB`), `level_value_mnemonic` = **name** (Bidibidi), `parent_level_value_id` | `seed/master_data.sql` |
| `g2p_attributes` | Code-list headers: `SECTOR`, `ASSISTANCE_TYPE`, `RPCMS_PROGRAMME`, `RPCMS_PARTNER` | seed (first two); **PBMS** (last two) |
| `g2p_attribute_values` | The codes in each list | seed; **PBMS rebuilds the RPCMS_* lists in full** on every programme/link change |

Screens show names and store codes, so renaming a place never splits it.

## 4. `awe` — approvals

Seeded by `run.sh seed` from `awe_meta_data/`:

| Table | RPCMS rows |
|---|---|
| `approval_policy` | four: `registry.intake_form.refugeehousehold`, `registry.intake_form.ngopartner`, `registry.change_request.refugeehousehold`, `registry.change_request.ngopartner` — all `forbid_self_approval = FALSE` (a one-person demo) |
| `approval_stage` | one stage per policy, "OPM review", mode `all` |
| `approver_rule` | one per stage: user `admin` |

At runtime AWE writes `approval_request`, `approval_task`, `approval_decision`,
`approval_event`, `webhook_delivery`. The **Tasks** page on :3000 is this
database's queue (via `/api/awe/my-tasks`), not a view of the registry — which
is why deleting a submission straight from SQL leaves a dead task behind
(`./run.sh reset-demo --orphans` clears those).

---

## 5. `pbms` — Odoo

PBMS models we create or touch (table = model name with `.` → `_`):

| Table | Model | Role |
|---|---|---|
| `g2p_program_definition` | `g2p.program.definition` (+ our fields) | A programme. RPCMS adds `is_refugee_programme` (= `target_registry == 'refugee_household'`), `rpcms_start_date/_end_date`, `rpcms_benefit_type`, `rpcms_recipient` (who receives it: the whole household or a group, 10 Dec 2026; since 18 Dec 2026 stored from the entitlement rule's multiplier), `rpcms_total_amount` (budget), `rpcms_benefit_code_id`. The amount per household (`rpcms_benefit_amount`) is no longer a column: it is read from the entitlement rule's `quantity` |
| `g2p_refugee_program_location_rel` | m2m | **Target area** of a programme |
| `g2p_refugee_location` | `g2p.refugee.location` (**ours**) | PBMS's **mirror** of the Master Data locations, synced hourly |
| `g2p_refugee_eligibility_rule` | `g2p.refugee.eligibility.rule` (**ours, retired 18 Dec 2026**) | Our old rule builder. Kept only so its rows survive; nothing reads it |
| `g2p_eligibility_rule_definition` | upstream (+ `rpcms_scope`) | **The eligibility rules**, edited in PBMS's Eligibility Rules tab: `<code>-SCOPE` (rule 1, locked, `rpcms_scope = true`) and the officer's own (`INTERSECT` / `EXCEPT`) |
| `g2p_benefit_codes`, `g2p_program_benefit_codes`, `g2p_entitlement_rule_definition` | upstream | `<code>-BEN`, max quantity, `<code>-ENT` — created by `_rpcms_provision` |
| `g2p_workflow_stage_definition` | upstream | "OPM approval" stages per programme |
| `g2p_agency` | upstream | A partner, **projected from the registry's NGOPartner** (`agency_mnemonic` = `PRT-…`) |
| `g2p_agency_program_benefit_codes` | upstream (+ our gate) | **Partner ↔ programme link** |
| `g2p_enrollment_cycle`, `g2p_disbursement_cycle` | upstream (+ `rpcms_end_date`, `rpcms_closed`, `rpcms_state`) | Enrolment cycles; disbursement cycles (we use them for entitlements and distribution, never payment). `rpcms_state` is computed since 18 Dec 2026: draft until a list is approved, then active, closed after Close cycle |
| `g2p_beneficiary_list` | upstream (+ `rpcms_rules_snapshot`, `rpcms_collected`) | **The unit of background work.** `eligibility_process_status`, `entitlement_process_status`, `workflow_approval_status`, `list_stage` |
| `g2p_refugee_eligibility_result` | **ours** | Per household: eligible?, explanation per rule, mismatch flag, `recipient_count` (people the aid is for) |
| `g2p_refugee_entitlement` | **ours** | Per household per cycle: amount, `assigned` / `superseded`; and, stored, `line_count`, `distributed_count`, `distributed_amount`, `distribution_started` (once true, a re-assignment never touches it) |
| `g2p_refugee_household_member` | **ours** (10 Dec 2026) | The household's members when the entitlement was assigned: ProGres ID, name, sex, age, relationship. A copy, so a line and its receipt keep saying who it was for |
| `g2p_refugee_distribution` | **ours** (10 Dec 2026) | **One person's share** of an entitlement: recipient, collector (an adult of the household for a child), amount, the verification (`beneficiary_auth_*`), `distributed/_at/_by`, `collected_by_*`, `receipt_number` (UNIQUE, `RCPT-<year>-NNNNNN`), `receipt_prints`. Only `collector_id` can be written directly; the rest only by the addon (11 Dec 2026) |
| `g2p_beneficiary_auth_provider`, `g2p_beneficiary_auth_transaction` | `g2p_beneficiary_authentication` (ours) | The eSignet client, and one row per verification attempt: expected and proved ProGres ID, outcome, reference, `used`. PBMS › Master Data › Authentication log (13) |
| `g2p_amp_record` | **ours** | A donor commitment (step 0) that a programme's budget draws on |
| `ir_config_parameter` | upstream | `g2p_pbms.staff_portal_api_url` and `g2p_pbms.keymanager_sign_application_id` are filled by the addon once, if empty (18 Dec 2026), for PBMS's cycle *View* screen |

## 6. `pbms_bgtask` — PBMS's worker output

| Table | Content |
|---|---|
| `beneficiary_list_details` | Per list: `registrant_details` JSON (`registrant_id` = the registry's `internal_record_id`, `entitlement` amounts), `entitlement_process_status` |
| `beneficiary_list_summary_household` (and `_farmer`, `_disability`) | Composition statistics per list |
| `disbursement_batch`, `disbursement_envelope` | Payment path — **unused** (R1) |

---

## 7. Who writes and who reads — across systems

| Database | Written by | Read by |
|---|---|---|
| `refugee_registry` | registry staff API, celery worker, `demo_seed.py`, `reset_demo.py`, bulk import | **PBMS Odoo addon** (`RPCMS_REGISTRY_DSN`), **PBMS celery worker** (`REGISTRY_ADAPTERS_REFUGEE_HOUSEHOLD_CONNECTION_STRING`) |
| `master_data` | `seed/master_data.sql`, **PBMS Odoo** (`RPCMS_MASTER_DATA_DSN`) | `master-data-api` (UI dropdowns), **PBMS Odoo** (location mirror) |
| `pbms` | Odoo; PBMS celery beat/worker update list status | **registry staff API** (`REFUGEE_PBMS_DB_DSN`: programme, links, target area) |
| `pbms_bgtask` | PBMS celery worker | **PBMS Odoo addon** (`RPCMS_BGTASK_DSN`) |
| `awe` | AWE service; `run.sh seed` | AWE |

Every cross-system access is direct SQL on a connection string. 08 lists each one
with its file.

## 8. Handy queries

```sql
-- refugee_registry: where is every submission in its life?
select s.submission_id, s.draft_status, s.approval_status,
       s.awe_request_id is not null as has_approval_task,
       s.register_ingest_process_status, s.register_ingest_process_last_error_code,
       coalesce(h.progres_id, p.organisation_name) as subject
from g2p_intake_form_submissions s
left join g2p_intake_form_refugee_households h on h.submission_id = s.submission_id
left join g2p_intake_form_ngo_partners p on p.submission_id = s.submission_id
order by s.first_created_at;

-- refugee_registry: a household and its members
select h.functional_record_id, h.household_size, m.member_name, m.relationship_to_head
from g2p_register_refugee_households h
left join g2p_register_household_members m on m.link_internal_record_id = h.internal_record_id;

-- refugee_registry: which programmes each household is in (and was withdrawn from)
select h.functional_record_id, e.programme_code, e.status, e.enrolled_at,
       e.withdrawn_at, e.withdrawn_reason
from g2p_rpcms_programme_enrolments e
join g2p_register_refugee_households h on h.internal_record_id = e.internal_record_id
order by 1, 2, e.enrolled_at;

-- pbms: the state of every eligibility / entitlement run
select id, program_id, list_stage, eligibility_process_status,
       entitlement_process_status, workflow_approval_status, rpcms_collected
from g2p_beneficiary_list order by id desc;

-- master_data: what the household form's programme/partner dropdowns offer
select attribute_id, value_code, value_display from g2p_attribute_values
where attribute_id like 'RPCMS_%' order by 1, sort_order;
```
