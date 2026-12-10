# 05 — Registry: execution traces

Each trace follows one action from the click to the table, naming the process,
file and function at every hop. `ext/` = `refugee-registry/refugee-extension/src/openg2p_registry_refugee_extension/`;
`core/` = `refs/registry-platform/core/openg2p-registry-core/src/openg2p_registry_core/`.

Where to read the logs for each hop:

| Process | `docker logs …` |
|---|---|
| UI (Next.js) | `refugee-registry-staff-ui` |
| Staff API | `refugee-registry-staff-api` |
| Celery beat (scans) | `refugee-registry-celery-beat` |
| Celery worker (ingests, runs `post_ingest`) | `refugee-registry-celery` |
| Approval engine | `func-gate-rp-awe-1` |
| ProGres / URSB / NGO Bureau | `refugee-mock-progres` / `-ursb` / `-ngo-bureau` |

---

## Trace A — The staff API starts

```
docker start refugee-registry-staff-api
└─ CMD: python3 -m openg2p_registry_staff_api.main migrate
   ├─ main.py: sys.modules["openg2p_registry_extensions"] = import openg2p_registry_refugee_extension
   ├─ IAMInitializer(); CoreInitializer()
   ├─ ExtensionsInitializer()  →  ext/app.py  Initializer.initialize()
   │    ├─ CoreInitializer().initialize()
   │    ├─ _install_component_override(G2PRefugeeIntakeFormDataService(), G2PIntakeFormDataService)
   │    ├─ DuplicateAssistanceCheckService(); SelfRelianceScoreService(); RpcmsBulkImportService()
   │    └─ RpcmsHouseholdImportController().post_init()      → routes /rpcms-household-import/*
   ├─ Initializer()   (staff API's own — its DB config wins: it runs last)
   └─ "migrate" ⇒ each Initializer.migrate_database()
        └─ ext/app.py migrate_database(): create_all ×24 tables, _add_missing_columns, _backfill
└─ then: gunicorn openg2p_registry_staff_api.main:app --workers 2   (UvicornWorker, :8000)
```

**Check it worked:** `curl -s localhost:18082/openapi.json | grep -c rpcms-household-import`
should print a non-zero count. If the import routes are missing, `post_init()`
did not run.

## Trace B — Any UI click reaches the staff API

```
browser  ──fetch /api/<something>──▶  Next.js route handler   (refugee-registry-staff-ui)
         cookies: X-Access-Token, X-ID-Token, X-Session-Id, X-CSRF-Token (httpOnly)
            └─ app/api/_lib/requireAuth.ts       reads X-Access-Token from the cookie
            └─ proxyToBackend / our pass-through   adds  Authorization: Bearer <token>
               POST http://staff-api:8000/<endpoint>     (alias → refugee-registry-staff-api)
                  └─ middleware (outermost first): Audit → CSRF (disabled) →
                     ValidateAndRefreshToken (sets request.state.auth) →
                     ResolvePermission (Keycloak client registry-staff-portal) → DataPolicy
                  └─ controller → controller_service → service (component registry)
```

The token matters beyond login: **finalizing a submission forwards it to AWE**
(Trace C step 3). `bearer_from_request(request)` (`core/helpers/auth_token.py`)
reads it from `request.state.auth` or the `Authorization` header.

## Trace C — Step 2 → 3: register an NGO partner, OPM approves it

### 1. Open the form — `create_submission`
UI: *NGO partner register › Create new submission › Register an NGO partner*.
Staff API → `G2PIntakeFormDataService.create_submission` →
**INSERT `g2p_intake_form_submissions`** (`draft_status=DRAFT`,
`approval_status=PENDING`, `form_id=refugee_ngo_partner_intake`).

### 2. Each section save — **our override runs here**
```
POST /intake-form-data/save…  →  G2PIntakeFormDataService.get_component()
   = G2PRefugeeIntakeFormDataService   (first in the component list — app.py moved it)
   └─ ext/register_domain/services/intake_validation.py
      save_intake_form_submission_with_session()
      ├─ _get_register_definition → mnemonic "NGOPartner"
      ├─ _verify_partners(payload)
      │    ├─ strip PARTNER_SERVER_OWNED
      │    ├─ _derive_location (operating area)
      │    ├─ _already_used(g2p_register_ngo_partners, …, ursb_registration_no)
      │    ├─ get_connector("ursb").verify_registration(no)      → GET mock-ursb /registrations/{no}
      │    ├─ get_connector("ngo_bureau").verify_permit(no)      → GET mock-ngo-bureau /permits/{no}
      │    ├─ functional_record_id = "PRT-" + ursb_no[-6:]
      │    └─ compliance_status = _compliance(ursb_ok, ngo_ok, permit_expiry)
      └─ super().save…  (platform)
           ├─ G2PRegisterDomainFactory.get_domain_service("NGOPartner")
           │    → G2PRegisterDomainServiceNGOPartner.validate_domain_attributes()
           │         (names, email; require_full_address — operating area down to the zone)
           └─ UPSERT g2p_intake_form_ngo_partners  (keyed by submission_id + internal_record_id)
```
A failing URSB/NGO check does **not** block the save — the record is kept with
`compliance_status = NON_COMPLIANT`.

### 3. Submit — `finalize_submission` starts the approval
```
G2PIntakeFormDataService.finalize_submission(submission_id, bearer_token, requester_sub)
 ├─ submission.draft_status = FINAL
 └─ G2PAweIntegrationService.start_intake_submission_workflow(…, bearer_token)
      ├─ find policy: g2p_registry_awe_policy_configurations (register + form)
      │     → policy_key "registry.intake_form.ngopartner"
      ├─ _require_bearer(bearer_token)    ← NO fallback: missing ⇒ AWE_BEARER_TOKEN_REQUIRED
      └─ AweHelper.create_request(token, policy_key, artifact registry.intake_form, callback_url)
           → POST awe:8000 …   (writes awe.approval_request + approval_task for user admin)
      submission.awe_request_id = <AWE request id>
```
If AWE is not enabled in the process (no `REGISTRY_STAFF_PORTAL_API_AWE_*`), this
returns early and the submission is FINAL with **no approval task** — it can never
be approved. HANDOVER §7.

### 4. OPM approves in *Tasks*
```
UI Tasks page  →  /api/awe/my-tasks  (AWE's queue, via g2p_awe_proxy_controller)
Approve        →  staff API submit_task_decision(bearer) → AWE records the decision
AWE            →  POST http://staff-api:8000/awe/webhooks/decision   (HMAC-signed callback)
staff API      →  g2p_awe_webhook_service.handle_decision_webhook
                  └─ _apply_terminal_event_for_intake_form_submission
                       → g2p_intake_form_submissions.approval_status = APPROVED
                         register_ingest_process_status = PENDING
```
Validation before approval: the UI hook `useIntakeFormValidation` calls
`/api/intake-form/validate-intake-form-submission` → staff API
`/validate_intake_form_submission` → `G2PIntakeFormDataService.validate_submission_for_approval`,
which runs every section's `validate_domain_attributes` again and then
`validate_intake_submission` (households: the merged programme check).

### 5. Ingest — up to 20 s later, **in the celery containers**
```
refugee-registry-celery-beat   (every REGISTRY_CELERY_BEAT_INGEST_DATA_BEAT_PRODUCER_FREQUENCY = 20 s)
 └─ intake_form_register_ingest_beat_producer:
      SELECT submissions WHERE approval_status = APPROVED AND register_ingest_process_status = PENDING
      → set PROCESSING, celery send_task("intake_form_register_ingest_worker", submission_id)
refugee-registry-celery
 └─ intake_form_register_ingest_worker.py
      ├─ INSERT g2p_register_ngo_partners           (the live record)
      ├─ INSERT g2p_register_history_ngo_partners   (audit)
      ├─ domain_service.post_ingest(register_id, row, session)        ← line 542
      │    = G2PRegisterDomainServiceNGOPartner.post_ingest
      │      COMPLIANT ⇒ validation_status = VALIDATED, else REJECTED + note
      └─ register_ingest_process_status = COMPLETED
```
**The worker does not construct our Initializer.** It finds the domain service
by name through the alias, but our intake override and bulk-import service are
not registered there. Logs for `post_ingest` are in `refugee-registry-celery`.

**Debugging "I approved it and nothing appeared":** check
`register_ingest_process_status` and `register_ingest_process_last_error_code`
on the submission; then `docker logs refugee-registry-celery-beat` (is beat
running?) and `docker logs refugee-registry-celery`.

## Trace D — Step 4: sign the MoU (a change request)

```
UI: partner record › edit › tick "Sign MoU (demo)"  →  change request on NGOPartner
 ├─ validate_domain_attributes: mou_sign_requested ⇒ live partner must be VALIDATED, not already SIGNED
 ├─ submit ⇒ start_change_request_workflow ⇒ AWE policy registry.change_request.ngopartner
 └─ approve in Tasks ⇒ AWE webhook ⇒ _apply_terminal_event_for_change_request
      └─ G2PRegisterChangeRequestService.approve_change_request_from_awe_webhook   (staff API)
           ├─ domain_service.pre_approve   → drop PARTNER_CR_SERVER_OWNED from the payload
           ├─ apply the change to g2p_register_ngo_partners (+ history row)
           └─ domain_service.post_approve  → mou_status = SIGNED, mou_signed_at/by,
                                              mou_reference OPM/DoR/<ref>/<year>, valid 1 year
```
UGPass is **not** called: signing is a demo checkbox, recorded with signer and time.

## Trace E — Step 6: register a refugee household with the form

Form `refugee_household_intake_form`, sections in order:
`hh_location` → `hh_members` (since 8 Dec 2026; `hh_identity` and
`hh_programme` are on the saved record only).

```
save hh_location  →  G2PRefugeeIntakeFormDataService._verify_households
   ├─ strip HOUSEHOLD_SERVER_OWNED (incl. progres_id, functional_record_id)
   ├─ _derive_location; _check_composition; _check_programme_and_location
   ├─ functional_record_id = the submission's own, or household_ids.next_household_id()
   │     → HH-<year>-<number> from sequence rpcms_household_number_seq
   └─ progres_id = the head's individual_progres_id, if the members were saved first
save hh_members   →  _verify_members, per person
   ├─ strip MEMBER_SERVER_OWNED; upper-case individual_progres_id
   ├─ _already_used × 2 — a member anywhere, or an old household's progres_id ⇒ refuse
   ├─ get_connector("progres").authenticate(individual_progres_id)   (skipped if
   │     already YES with this ID on this submission)
   │     POST mock-progres /v4/authenticate → {outcome YES|NO, reference PGV4-AUTH-…, authenticated_at}
   │     unreachable ⇒ refuse "needs a connection";  NO ⇒ refuse, naming the person
   ├─ last_auth_outcome/_reference/_at = that person's answer
   └─ head's ID → household_progres_id on every member, progres_id on the household's intake row
   then validate_domain_attributes: every member has an ID, once; one HEAD; …
ingest (after approval) → post_ingest → recompute_composition
   └─ size/counts from the members; household progres_id + last_auth_* = the head's
   └─ validate_domain_attributes → require_full_address (full_address.py):
      the location must be a ZONE (region › district › settlement › zone), else refused
   └─ _check_programme_and_location: merges with the saved half; once programme
      AND location exist → G2PRegisterDomainServiceRefugeeHousehold.check_programme
         _pbms_rows(REFUGEE_PBMS_DB_DSN):
           g2p_program_definition   ACTIVE, target_registry = refugee_household, not ended
         recursive CTE over g2p_refugee_location ∩ g2p_refugee_program_location_rel → inside target area
         (no partner check since 8 Dec 2026 — who serves follows from the zone)
save hh_members  (section_register_id = HouseholdMember)
   └─ G2PRegisterDomainServiceHouseholdMember.validate_domain_attributes
        names, sex, age 0–120, relationship, exactly one HEAD, no person twice
finalize ⇒ AWE (policy registry.intake_form.refugeehousehold) ⇒ approve
   └─ validate_intake_submission re-runs check_programme on all sections at once
ingest (celery) ⇒ g2p_register_refugee_households + g2p_register_household_members (+ history)
   └─ post_ingest (household and each member) ⇒ recompute_composition
        household_size, number_of_children (<18), female, male — counted from members
```

The programme/partner dropdowns on the form are fed by Master Data attributes
`RPCMS_PROGRAMME` / `RPCMS_PARTNER`, which **PBMS publishes** (07 Trace A).

## Trace F — Step 6 in bulk: CSV import

Entry points: UI (*Import from file* › *Upload and check a CSV*, 09), HTTP
`/rpcms-household-import/*`, or `./run.sh import …`. All drive
`ext/bulk_import/service.py` `RpcmsBulkImportService`.

**The file has no required column names.** A partner uploads the spreadsheet it
already has; the columns are matched to the form's fields in step 2, and only
then is anything validated. The *schema* every row is judged against is the
intake form itself (`ext/bulk_import/fields.py`, 04 §10).

| Stage | Call | Checks | Writes |
|---|---|---|---|
| **1 Upload** | `POST /upload` → `stage(file_name, bytes, uploaded_by)` | `contract.read_any_csv` — **shape only**: UTF-8, one header row, no blank or duplicate header, at least one data row. Any column names are accepted | `g2p_rpcms_import_batches` state `UNMAPPED`, with `raw_csv`, `headers` and a suggested `column_mapping`. REJECTED + `file_errors` if the shape is unusable — nothing else stored |
| | `suggest_mapping` / `_saved_mapping` | Field name, then label, then both normalised. A mapping confirmed for these exact headers before is **reused outright** (`g2p_rpcms_import_mappings`, keyed by a digest of the header row) | — |
| **2 Match columns** | `GET /batches/{id}/columns` then `POST` → `apply_columns(mapping, remember)` | `check_mapping`: every required field mapped, no column used twice, no column that is not in the file. Then per row `check_values` — required, allowed values, pattern **and its message**, length, date, number — all read from the form, plus `EXTRA_RULES` (name, age range) imported from the domain service the form itself uses. Then `group_records`, keyed by `group_key(household column)` — trimmed, upper-cased: since 10 Dec 2026 the column is a **temporary label** of the officer's own (`HH-1`, `HH-2`; `fields._HOUSEHOLD_LABEL_PATTERN`), no longer required to be one of the household's ProGres IDs (that still works) — one HEAD, lines that agree with each other, the same person twice | **Replaces** whatever the last mapping staged: `…_import_households` (`READY`/`INVALID`), `…_import_members`. Errors name the **file's own column**, which is what the officer has to fix |
| | | Re-runnable until something is submitted; refused afterwards (*"…already been submitted…"*) | `column_mapping`, `mapped_columns_by/_at`; the mapping is remembered |
| 2b Reference | `_reference_checks(drafts, group_by)` (one query each) | ProGres ID already registered / pending; location exists in PBMS's mirror **and is a zone** — an empty location, a settlement, a district or a region is INVALID with *"…not a full address. Give the zone code…"* (8 Dec 2026) | household state and `errors` |
| | `_location_chains` | Resolves each location's parent chain once (recursive CTE on `g2p_refugee_location`) | `geo_hierarchy` on the household row |
| **3 ProGres** | `POST /batches/{id}/authenticate?limit=1` (the UI loops) → `authenticate` | Refuses (409) before the columns are matched. One household per call, file order, resumable; **no DB session held across the HTTP call** (pool is 2 wide) | `progres_outcome/_reference/_at`, state `AUTHENTICATED` / `NOT_AUTHENTICATED` / `PROGRES_UNAVAILABLE` |
| **4 Submit** | `POST /batches/{id}/submit?limit=1` → `submit(…, bearer_token, requester_sub)` → `_submit_one` | `create_submission` → `save_intake_form_submission` for `hh_location`, then `hh_members` with each included person's `individual_progres_id` — **not `hh_programme`**, not `hh_identity` (**through the override**: ProGres is asked again per person, and the household is issued HH-…) → `finalize_submission(bearer_token=…)` ⇒ AWE. Any failure ⇒ `delete_submission` of the half-built draft | household `SUBMITTED` + `submission_id`, or `SUBMIT_FAILED` + `submit_error`. The register row lands with `programme_code` and `registered_by_partner` **empty** |
| **5 Approve** | `POST /batches/{id}/approve?limit=1` (the UI loops) → `approve(…, bearer_token)` | Refuses (403) without a staff token — an approval is recorded against a person, so there is **no service-token fallback** here, unlike submit. Per submission: `list_tasks_for_request` → the open task → `submit_task_decision(action="approve", artifact_type="registry.intake_form", current_stage)` through the platform's own `G2PAweProxyControllerService`, so every check the Tasks screen runs still runs. One refusal is named and the pass continues | Nothing of ours: AWE records the decision and calls the registry back, and the platform ingests the submission into the register. Our `summary` reads the result from `g2p_intake_form_submissions.approval_status` |
| Approval (the other way) | Tasks › Form Submissions, as Trace C 4–5 | | the same, and both agree: the counts are **read** from the submission table on every request, never mirrored onto the batch |

`_recount` derives every batch counter from household states after each pass —
counters are never incremented.

State machine: `UNMAPPED` → (match columns) → `STAGED` →
`AUTHENTICATING`/`AUTHENTICATED` → `SUBMITTING` → `COMPLETED`.

**Approving is on the import screen** (25 Nov 2026). A submitted household is
an intake submission, not a register row, so the assignment screen could not
see it and an import looked like it had done nothing. The gate did not move —
the walk did: *Approve and register* takes the same decision, by the same
route, with the officer's own token, instead of making them find the same five
submissions again in Tasks. `awaiting_approval` / `approved` / `rejected` on
the summary and `approval_status` on each household row are **derived from the
platform's submission table on every read**, so a submission approved from the
Tasks queue shows here too. The register row appears a moment after the
decision, when AWE's webhook arrives — the screen is not lying when it briefly
shows approved-but-not-yet-visible.

**The programme step is gone from the import** (24 Nov 2026). There used to be
a gate `2c` between 2 and 3 — a programme and a partner chosen for the whole
upload, written onto every staged household, state `MAPPED`. It is removed:
`map_programme`, `programmes`, `_target_area`, the `MAPPED` state, the batch's
`programme_code`/`registered_by_partner` columns, `POST /batches/{id}/programme`,
`GET /programmes`, the `ProgrammeMapper` component and `./run.sh import map`
no longer exist. Who serves a household and under which programme is decided
over the **register**, after approval — Trace G.

The **bearer token** reaches `finalize_submission` only via the HTTP route
(`bearer_from_request`). The CLI has no staff session: it prints
`approval_workflow_note()` before submitting, because in that container AWE is
unconfigured and submissions would be created with no approval task.

## Trace G — Step 6b: enrol a household in programmes (its partners follow from its zone)

**Entry:** `/en/rpcms-assign/programme` (modes *Enrol households* and
*Enrolled · withdraw*) → `/api/rpcms-assign/*` (Next route handler) →
`/rpcms-assignment/*`, or `./run.sh assign …`. All drive
`ext/assignment/service.py` `RpcmsAssignmentService`.

**The pool is the REGISTER, not an upload.** Every ACTIVE household, whatever
brought it in — a CSV, or one typed into the staff form. That is the whole
reason this is not part of Trace F: the decision is often taken days later,
over households from several files.

**A household may be in several programmes** (8 Dec 2026). Each enrolment is a
row in `g2p_rpcms_programme_enrolments` (03 §2.7). The one thing refused is
**the same benefit twice**: a household already ACTIVE in another programme
whose `rpcms_benefit_type` is the same and whose dates overlap (`overlaps`; an
open end runs forever). The rule needs every refugee programme's benefit and
dates, so `_programme_terms` reads them from PBMS — running or not, because an
ended programme's enrolment still says what was received in its period — and
if PBMS is down the run is refused, never guessed.

**Nobody assigns a household to a partner** (8 Dec 2026; the partner screen,
`/assign-partner` and `/partners/{ref}/programmes` are gone). The partners
serving a household under a programme are **computed, never stored**: the
partners PBMS has linked to that programme (`g2p_agency_program_benefit_codes`)
**whose zone is the household's zone**. Several → shared; none → *"No partner
serves this location yet"*, which does not stop the enrolment. Linking or
unlinking in PBMS changes who serves whom at once, with nothing to reassign.
`registered_by_partner` now only records who registered the household.

| Stage | Call | Checks | Writes |
|---|---|---|---|
| Open | `GET /overview` | — | — (counts: total, without programme, in at least one, `enrolments`, address incomplete) |
| | `GET /programmes` | PBMS: ACTIVE, both refugee predicates, not ended. Each with its benefit type and label, dates, target area codes and names and its linked partner refs. PBMS down → `AssignmentError` | — |
| | `GET /partners` | Each partner's zone, `full_address`, and `partner_blockers`. A blocked partner is **returned, not hidden** — with its reason | — |
| | `GET /locations` | PBMS's mirror `g2p_refugee_location`, flat | — |
| **Pool** | `GET /households?programme=none&for_programme=PRG-…&location_code=…&search=…&min_age=&max_age=` | `programme` is `none` (no ACTIVE enrolment), `any`, or a code (ACTIVE in it — the withdraw mode's list). `for_programme` keeps only households **inside its target area** and **not already in it**, counting the rest in `outside_target_area` and `already_enrolled`. Location matches **at or below** that place. Age is *has a member in this range*. Each row carries `household_ref`, `programmes` (its ACTIVE codes), **`clash`** (the double-benefit reason, or null), `number_of_elderly_members`, `address_complete` / `address_stops_at`, `registered_by`, `served_under` and `serving_partners` | — |
| **Enrol** | `POST /assign-programme {programme_code, household_ids}` → `assign_programme` → `_enrol` | Programme known, active, not ended, with a target area (`_programme`), and the terms of all programmes (`_programme_terms`) — **once, for the whole run**. Then per household: still in the register, still ACTIVE, **address down to the zone**, **inside the target area** (`_inside`), *not already enrolled in this programme*, **no `benefit_clash`** with the programmes it is already ACTIVE in. **No partner check** | one ACTIVE `g2p_rpcms_programme_enrolments` row; `…refugee_households.programmes` refreshed; one `g2p_rpcms_assignments` row (`None → code`), its `partner_ref` holding the partners serving it at that moment, or empty |
| **Withdraw** | `POST /withdraw-programme {programme_code, household_ids, reason}` → `withdraw_programme` | A reason of at least 3 characters. Per household: ACTIVE in this programme, else *"not enrolled in …"*. The programme **need not be running** | the enrolment → `WITHDRAWN`, `withdrawn_by/_at/_reason`; `programmes` refreshed; trail row `code → None` with the reason in `note`. Its other enrolments are untouched |
| Trail | `GET /history[?internal_record_id=]` | — | — (each row with `action` ENROL / WITHDRAW and `note`) |

**Every address reaches the zone.** `register_domain/services/full_address.py`
(`require_full_address`) is called by both domain services'
`validate_domain_attributes` — every intake section save, every change request,
and the submission — so a household or a partner cannot be saved at a
settlement, a district or a region. The CSV import refuses the same in its
reference checks (Trace F). Records made before 8 Dec 2026 may still stop
higher: the pool shows them with `address_stops_at`, the overview counts them,
and enrolling one is refused by name until a change request gives the zone.

**A move cannot strand an enrolment.** The household domain service's
`check_enrolments_still_fit` runs on every change request: for each ACTIVE
enrolment it calls `check_programme(..., running_only=True)`, so a new zone
outside a running programme's target area is refused with *"Withdraw it from …
on the Assign households screen first"*.

**The location filter looks down only.** A filter on `L` matches a household
at `L` (`geo_lowest_level_value_id`) or below it (`L` appears in the
`geo_code_hierarchy_json` chain).

**Partial refusal is the normal outcome, and it is not an error.** The enrol
reply carries `action: "ENROL"`, `assigned`, `skipped`, `in_other_programmes`
(how many were already in another programme — the point of the change),
`without_partner` and `not_assigned[]` — every household that did not go
through, named, with its own reason (*"outside PRG-2026-001's target area
(West Nile › Yumbe › Bidibidi)"*, *"already receives cash for food under
PRG-2026-001 (2026-01-01 to 2026-12-31)"*). The withdraw reply carries
`action: "WITHDRAW"`, `withdrawn`, `skipped`, `not_withdrawn[]`. Only a refusal
of the WHOLE run — an unknown or ended programme, one with no target area,
PBMS unreachable, no reason given — raises.

**The register is written in place**, and deliberately: this is the same
pattern `recompute_composition` uses for values the registry derives rather
than a reviewer types. An enrolment is not a correction of what the household
told us; it is OPM recording a decision *about* it, so it does not go through
the change-request and approval machinery that exists to protect the
household's own data. The audit trail is `g2p_rpcms_assignments` (03 §2.7) —
a separate honest log rather than a fabricated change request in the
register's own history.

**PBMS picks it up with no further step.** Eligibility is scoped by
`[('enrolled_in', '=', code)]` — an `EXISTS` on the enrolments table (06, 07
Trace C) — and `rpcms_db.py` counts through the same table, so a household
enrolled here is counted by its programme immediately; withdrawn, it drops out
at the next eligibility run. `rpcms_household_count` rises and the programme's
*next step* asks for eligibility to be re-run. Its results and entitlements
carry **Served by**, worked out the same way
(`program._rpcms_serving_by_zone()`).

## What is not wired

| Thing | Exists | Missing |
|---|---|---|
| **Assistance ledger** | Table, three constraints, domain service, `DuplicateAssistanceCheckService`, `AssistanceReferralService`, tests | No intake form, no endpoint, no flow writes a ledger row. Entitlements assigned in PBMS are **not** recorded here |
| Referrals | Table, model, service | Created only by the ledger path above |
| Self-reliance survey | Table, `SelfRelianceScoreService` (placeholder formula) | No form, no caller |
| ID renewal requests | Table | No form, no caller |
| UGPass / AMP / NIMES | Connectors and mocks | No caller |
| Registry → PBMS duplicate rule | `CrossPartnerDuplicateRule` in the adapter | Switched off (`REGISTRY_ADAPTERS_DUPLICATE_*` empty) |
