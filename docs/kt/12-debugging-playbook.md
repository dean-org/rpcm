# 12 — Debugging playbook

## 1. First three moves, always

```bash
cd refugee-registry
./run.sh status                                   # is everything Up? which UI is on :3000?
docker logs --since 10m <container> 2>&1 | tail -80
docker exec -it func-gate-rp-postgres-1 psql -U postgres -d refugee_registry   # look at the row
```

Then decide **which process owns the step** (01 §4, 05, 07) and read *its* log —
the most common mistake is reading the staff API's log for something the celery
worker did.

| Step / thing | Log to read |
|---|---|
| Form save, validation messages, ProGres/URSB calls, bulk import | `refugee-registry-staff-api` |
| "Approved but not in the register", `post_ingest`, partner VALIDATED/REJECTED, household composition | `refugee-registry-celery` (and `-celery-beat` for "is it being picked up at all") |
| Approval tasks | `func-gate-rp-awe-1` |
| Programme buttons, partner gate, results collection | `refugee-pbms-odoo` |
| Eligibility / entitlement computation | `refugee-pbms-celery-worker` (and `-celery-beat`) |
| Import screens, 401/503 from `/api/rpcms-import` | `refugee-registry-staff-ui` |
| **Import entries missing from the UI** | not a log — `./run.sh status`: which UI holds :3000 (09 §Who owns port 3000) |
| External answers | `refugee-mock-progres`, `-ursb`, `-ngo-bureau` |

## 2. Symptom → cause → where to look

### Registry

| Symptom | Likely cause | Check / fix |
|---|---|---|
| Form shows old fields/labels after `seed` | Staff API caches form metadata | `./run.sh seed` restarts it; or `docker restart refugee-registry-staff-api` |
| `SYS-ERR-001` on a record's Edit | A tab label is not a valid translation key, or a domain service is missing | HANDOVER §7; `test_platform_contract.py`, `test_intake_form_fixes.py` |
| "ProGres v4 did not authenticate UGA-…" | ID unknown/inactive in the mock | `curl localhost:18101/__mock__/known-ids`; use `UGA-0060xxxx` |
| "ProGres v4 could not be reached" | Mock down or a fault left on | `curl -X POST localhost:18101/__mock__/reset` |
| "PBMS cannot be reached, so the programme cannot be checked" | `refugee-pbms-postgres` down, or not on the platform network | `docker ps`; `docker network inspect func-gate-rp_default` |
| "… is not a refugee programme in PBMS" / "not linked" / "outside the target area" | Exactly what it says — the PBMS data | Odoo › the programme: status, partners, target locations |
| Programme/partner dropdown empty on the household form | Nothing ACTIVE with a linked partner published | Odoo; then `./run.sh pbms` (republishes). SQL: 03 §8 last query |
| Location dropdown empty | Master Data not seeded | `./run.sh seed-master-data` |
| Approved, nothing in the register | Ingest not run or failed | `select register_ingest_process_status, register_ingest_process_last_error_code from g2p_intake_form_submissions …`; `docker logs refugee-registry-celery-beat`, `refugee-registry-celery` |
| Submission stuck PENDING, no task in Tasks | `awe_request_id` NULL — finalized without AWE | HANDOVER §7 ("unapprovable"); delete through `delete_submission`, submit again from the UI |
| **`AWE_BEARER_TOKEN_REQUIRED`** | `finalize_submission` got no staff token | 09 §4. From the UI: session lost / staff API older than the fix. From a script: expected — use the UI |
| Tasks list shows records that no longer exist | Submission deleted by SQL; its AWE request stayed | `./run.sh reset-demo --orphans` (dry run), then `--yes` |
| Dashboard counters stuck at 0 | Summary cache | Set to 5 s already (`…CACHE_SUMMARY_EXPIRES_IN_SECONDS`); reload after 5 s |
| `Table … is already defined for this MetaData instance` | Extension imported under two names in one process | 04 §2 "The alias trap" |
| `No module named 'openg2p_registry_extensions'` | A script that never created the alias | Alias first, as `scripts/bulk_import.py` does |
| `'NoneType' object has no attribute …` on `get_component()` | Script without the component registry | Run the extension's `Initializer().initialize()` (see `scripts/bulk_import.py` `_wire`) |
| Requests hang / `QueuePool limit` | DB pool is **2** wide; something holds a session across a slow call | HANDOVER §7; never hold a session across HTTP |
| New column missing after an edit | Image not rebuilt (code is copied in) | Rebuild staff-api (+celery); migrate adds additive columns |

### Bulk import

| Symptom | Cause |
|---|---|
| File refused, nothing stored | A header problem — the batch's `file_errors` lists them; a `programme_code` column is refused by name |
| *Authenticate* disabled / 409 | No programme chosen for the file yet |
| Whole batch INVALID after choosing a programme | Locations outside its target area (issues tagged `check: target_area`); choose another programme to re-evaluate |
| `PROGRES_UNAVAILABLE` | Mock unreachable/faulted — not a refusal; run *Authenticate* again |
| `SUBMIT_FAILED` | `submit_error` on the row says why (validation, AWE). The household stays submittable |
| "draft submission was left behind … `<id>`" | The cleanup failed too (environmental). Delete that submission through `delete_submission` |

### PBMS

| Symptom | Cause / check |
|---|---|
| Addon change not visible | Image built but container not recreated, or addon not upgraded → `./run.sh pbms` |
| An enrolment list finds no households | None ACTIVE-enrolled in this programme (`g2p_rpcms_programme_enrolments`, `status = 'ACTIVE'`) with `record_status = ACTIVE` in the registry. Enrol them on the Assign households screen |
| Eligibility finds nobody although households are enrolled | The `-SCOPE` rule still says `programme_code` — the module is older than 17.0.1.0.3. `./run.sh pbms` upgrades it and the migration rewrites the rule to `enrolled_in`; check with `select name, pbms_domain from g2p_eligibility_rule_definition where name like '%-SCOPE'` |
| Enrolling is refused: *already receives … under PRG-…* | Intended: same benefit type, overlapping dates. `select program_mnemonic, rpcms_benefit_type, rpcms_start_date, rpcms_end_date from g2p_program_definition` shows why; withdraw from the other programme first if it should move |
| *Delivered* is lower than the ledger total for the programme's households | Intended since 8 Dec 2026: only rows of the programme's benefit type, handed over within its dates, count for it |
| Eligibility stays "processing" | `refugee-pbms-celery-beat` not running, or the worker errored → its log; `select … from g2p_beneficiary_list order by id desc` |
| Results never appear | The cron reads them back every minute (`rpcms_collected` on the list); check `eligibility_process_status` is `complete` |
| *Approvals* says "No pending approvals" but a list is pending | The queue shows only lists whose stage group the user is in: give the approver *Enrolment Approval* / *Disbursement Approval* (PBMS › Settings › Users) |
| A cycle's *View* raises an error / Beneficiaries is empty | `g2p_pbms.staff_portal_api_url` unset or the staff API (`refugee-pbms-staff-api`) down; the addon sets the URL on upgrade to 17.0.1.0.5 |
| A disbursement cycle stays *Awaiting approval* | Its list is not approved yet: PBMS › Approvals. `rpcms_state` is computed from the cycle's lists (18 Dec 2026) |
| An eligibility rule is refused | Intended for refugee programmes: rule 1 (`-SCOPE`) is locked, and other rules must be number 2+ and `INTERSECT` / `EXCEPT` (a `UNION` would add households not assigned to the programme) |
| "only one entitlement rule" / multiplier refused | One entitlement rule per refugee programme; its multiplier is empty (per household) or a recipients field, and is locked once aid was distributed |
| `mismatch = True` on a result | PBMS's verdict ≠ the rule explanation. A real bug: compare the programme's rules (`g2p_eligibility_rule_definition`) with the list's `rpcms_rules_snapshot` |
| "Cannot reach the RPCMS registry (RPCMS_REGISTRY_DSN)" | Platform Postgres down or Odoo not on the platform network |
| Partner cannot be linked | The gate's message lists the blockers (validation, MoU, compliance, permit) — fix them in the registry |
| Entitlements stay "PBMS computing…" | Worker still running or failed; `beneficiary_list_details.entitlement_process_status` in `pbms_bgtask` |
| "RPCMS records entitlements; it does not disburse" | Correct behaviour: refugee disbursement lists are never approved (R1) |
| Notification panels pile up and never close | Fixed 24 Nov. If it returns: `_notify` in `g2p_refugee_programme/models/program.py` must pass `sticky=False` (Odoo auto-closes after 4 s and pauses on hover) |
| A notification has no visible close button | It has one — Odoo always renders `o_notification_close`. The theme used to colour it white on Odoo 17's white body. Check `.o_notification_close` in `pbms_theme_extension/static/src/css/style.css`, then §4 |

## 3. Follow one household end to end

```sql
-- 1. registry: the submission and its approval / ingest state
select submission_id, draft_status, approval_status, awe_request_id,
       register_ingest_process_status, register_ingest_process_last_error_code
from g2p_intake_form_submissions s
join g2p_intake_form_refugee_households f using (submission_id)
where f.progres_id = 'UGA-00600006';

-- 2. registry: the live record and its members
select internal_record_id, programmes, registered_by_partner, household_size,
       last_auth_outcome, last_auth_reference
from g2p_register_refugee_households where progres_id = 'UGA-00600006';
-- its enrolments (programmes is only a copy; this is the truth)
select programme_code, status, enrolled_at, withdrawn_at, withdrawn_reason
from g2p_rpcms_programme_enrolments where progres_id = 'UGA-00600006';
-- progres_id is the head's ProGres ID; functional_record_id is HH-<year>-<n>
-- (or the head's ID for a household registered before 8 Dec 2026).

-- 3. pbms: was it evaluated, and what did PBMS say?
select household_ref, eligible, explanation, mismatch, evaluated_at
from g2p_refugee_eligibility_result where household_ref = 'UGA-00600006';

-- 4. pbms: entitlements
select household_ref, amount, state, assigned_at
from g2p_refugee_entitlement where household_ref = 'UGA-00600006';
```

## 4. An Odoo CSS/JS change does not show up

Odoo serves the backend as **compiled asset bundles**, so editing a `.css` or
`.js` file in an addon is three steps, not one:

```bash
# 1. the file must be in the IMAGE
cd refugee-registry && ./run.sh pbms       # rebuild + upgrade all four addons
docker exec refugee-pbms-odoo grep -n "<your change>" \
  /opt/odoo/extraaddons/pbms-extensions/<addon>/static/src/css/style.css

# 2. the owning MODULE must be upgraded (run.sh now does all four, theme included)

# 3. the compiled BUNDLE must be regenerated - an upgrade alone may not do it.
#    This is exactly Settings > Technical > "Regenerate Assets Bundles":
#    unlink every ir.attachment whose url is /web/assets/%, then reload.
```

**Verify what is really served** (not what is on disk): read the stylesheet
link off the backend page and fetch that exact URL — its hash changes whenever
the sources change.

```bash
curl -s -c jar -X POST http://localhost:18069/web/session/authenticate \
     -H 'content-type: application/json' \
     -d '{"jsonrpc":"2.0","params":{"db":"pbms","login":"admin","password":"admin"}}' -o /dev/null
curl -s -b jar http://localhost:18069/web | grep -oE 'href="[^"]*\.css[^"]*"'
curl -s -b jar "http://localhost:18069/web/assets/<hash>/web.assets_web.min.css" | grep -o "<your rule>"
rm -f jar        # it holds a live session - do not leave it lying around
```

## 5. The traps — in `docs/HANDOVER.md` §7

Not repeated here; read them. The ones that bite first: never `docker volume
prune`; never re-run the platform's `run-compose-gate.sh`; the staff API caches
forms; `section-editable` must be absent; every register needs a domain service;
the alias trap; `post_init()` mounts routes; the 2-connection pool; a PK default
applies at flush; finalizing needs the caller's token; a process without AWE
config creates unapprovable submissions.

## 6. Inconsistencies found while writing this KT

None of these break the running system today. They are stale comments, dead
paths and half-wired features — each one can mislead a reader or bite later.

| # | Where | What | Impact |
|---|---|---|---|
| 1 | `ext/connectors/base.py` module docstring | Says selection is by `RPCMS_<SYSTEM>_CONNECTOR` / `RPCMS_<SYSTEM>_BASE_URL`. The code (`factory.py`) reads **`REFUGEE_<SYSTEM>_*`** | Setting the documented variable does nothing |
| 2 | `ext/connectors/base.py`, comment above AMP | Describes "the Refugee PBMS service (refugee-pbms/) … refugee_pbms_connector" — the **retired** `:18200` console | Misleading only |
| 3 | `ext/connectors/factory.py` | Promises a hard error when a base URL is missing; every system has a default URL (including `amp` and `nimes`, whose containers do not exist), so the error is unreachable | A misconfiguration would call a non-existent host instead of failing loudly |
| 4 | `meta_data/register-metadata/g2p_register_definitions.sql` comment | Says ProGres plugs into the platform's registrant-authentication model. It does not — `intake_validation.py` explains why it runs at the intake hook instead. `requires_registrant_authentication = TRUE` with an empty providers table | Misleading; the flag has no RPCMS effect |
| 5 | `refugee-registry/docker/db-seed/Dockerfile` | `COPY docker/db-seed/seed-data/` — that directory does not exist | The image would fail to build. Not used locally (Helm path only) |
| 6 | PBMS `ir_config_parameter` | ~~`g2p_pbms.staff_portal_api_url` is not set~~ | **Fixed 18 Dec 2026**: the addon fills it (and the sender id) once, if empty — PBMS's cycle *View* screen needs both |
| 7 | `ext/app.py` | Registers `SelfRelianceScoreService`; nothing calls it | Dead at runtime (tested in isolation). The duplicate pre-check was removed with the ledger (17 Dec 2026) |
| 8 | `ext/register_domain/id_generator/` | Prefixes for every register; all registers have `functional_id_generation_required = FALSE` | Dormant |
| 10 | `partner_blockers` | Exists twice — `ext/.../domain_services.py` and `g2p_refugee_programme/models/rpcms_db.py` | Must be changed in both places together |
| 11 | Two registers (survey, renewal) | Tables, models and services, but no intake form | Cannot be created from the UI. (The ledger and referral registers were retired on 17 Dec 2026: off the screens, tables dormant.) |

When you fix one, remove its row.
