# 08 — How the registry and PBMS are connected

## 1. The short version

There is **no API between the registry and PBMS.** They are connected by
**direct, mostly read-only SQL** on each other's databases, plus **one write**:
PBMS publishes two code lists into Master Data, which the registry's form reads.

```
                     ┌───────────────────── master_data ─────────────────────┐
                     │ g2p_geo_level_values       g2p_attribute_values        │
                     │ (locations, seeded)        RPCMS_PROGRAMME / _PARTNER  │
                     └───▲──────────▲──────────────────▲──────────────▲───────┘
         seed (run.sh) ──┘   ⑥ read │         ⑤ WRITE  │              │ ⑦ read (master-data-api)
                                    │   (rebuild lists) │              │
 ┌──────────────────────────────────┴──────┐          ┌─┴──────────────┴──────────────┐
 │ PBMS                                    │          │ REGISTRY                       │
 │  refugee-pbms-odoo  (g2p_refugee_       │ ② read   │  refugee-registry-staff-api    │
 │  programme addon)  ─────────────────────┼─────────▶│  refugee_registry DB           │
 │  refugee-pbms-celery-worker (adapter) ──┼─③ read──▶│   g2p_register_refugee_        │
 │                                         │          │   households, …ngo_partners    │
 │  pbms DB ◀──────────────────────────────┼─① read───┤  (domain_services._pbms_rows)  │
 │  g2p_program_definition, agency links,  │          │                                │
 │  g2p_refugee_location, target areas     │          │                                │
 └─────────────────────────────────────────┘          └────────────────────────────────┘
```

## 2. Every connection

| # | Direction | Connection string variable | Set in | Used by (file → function) | Tables | When |
|---|---|---|---|---|---|---|
| ① | Registry **reads** PBMS | `REFUGEE_PBMS_DB_DSN` = `postgresql://pbms_user:pbmspass@refugee-pbms-postgres:5432/pbms` | `docker-compose.yaml` (staff-api) | `register_domain/services/domain_services.py` → `_pbms_rows` ← `check_programme`; `assignment/service.py` → `programmes`, `_programme`, `_programme_terms` (benefit type and dates, for the same-benefit rule); `bulk_import/service.py` → `programmes`, `_target_area`, `_reference_checks`, `_location_chains` | `g2p_program_definition`, `g2p_agency_program_benefit_codes`, `g2p_agency`, `g2p_refugee_location`, `g2p_refugee_program_location_rel` | Every household section save that carries programme + partner + location; before approval; every bulk-import upload and mapping |
| ② | PBMS Odoo **reads** the registry | `RPCMS_REGISTRY_DSN` = `postgresql://registry_user:functest123@postgres:5432/refugee_registry` | `docker-compose.pbms.yaml` (pbms-odoo) | `g2p_refugee_programme/models/rpcms_db.py` → `registry_partners`, `programme_households`, `count_programme_households`, `programme_delivered` | `g2p_register_ngo_partners`, `g2p_register_refugee_households`, **`g2p_rpcms_programme_enrolments`** (8 Dec 2026), `g2p_register_assistance_ledger` | Link wizard, the partner gate, household counts, result collection |
| ③ | PBMS worker **reads** the registry | `REGISTRY_ADAPTERS_REFUGEE_HOUSEHOLD_CONNECTION_STRING` (same DSN) | `docker-compose.pbms.yaml` (`x-adapters`, worker + staff API) | `registry-adapters` → `RefugeeHouseholdDB.iter_eligible_ids`, `fetch_by_ids`, `search_beneficiaries` | `g2p_register_refugee_households`, **`g2p_rpcms_programme_enrolments`** (the `enrolled_in` EXISTS, 8 Dec 2026) (and the ledger, if the duplicate rule is ever switched on) | Every eligibility and entitlement run |
| ④ | PBMS Odoo **reads** its worker's output | `RPCMS_BGTASK_DSN` = `…@pbms-postgres:5432/pbms_bgtask` | `docker-compose.pbms.yaml` | `rpcms_db.list_registrants` | `beneficiary_list_details` | Result collection (cron every minute, *Refresh*) |
| ⑤ | PBMS **writes** Master Data | `RPCMS_MASTER_DATA_DSN` = `postgresql://master_data_user:functest123@postgres:5432/master_data` | `docker-compose.pbms.yaml` | `program.py` → `rpcms_publish_to_master_data` | `g2p_attributes`, `g2p_attribute_values` (`RPCMS_PROGRAMME`, `RPCMS_PARTNER`) | Programme create/write, partner link/unlink, hourly cron, install, `run.sh` |
| ⑥ | PBMS **reads** Master Data | `RPCMS_MASTER_DATA_DSN` | | `location.py` → `rpcms_sync_from_master_data` | `g2p_geo_level_values`, `g2p_geo_levels` | Hourly cron, install, *Sync*, `run.sh` |
| ⑦ | Registry UI **reads** Master Data | `MASTERDATA_BACKEND_API_URL` (UI) → `master-data-api` | gate compose / our `staff-ui` service | UI route `/api/attributes/values` → `/attributes/get_attribute_values` | `g2p_attribute_values`, geo values | Opening the household form (programme, partner, location dropdowns) |

Plus `run.sh seed_master_data` writing locations and code lists into
`master_data` on every start.

**Writes into the other system's database: none**, apart from ⑤ into the
shared `master_data`. The registry never writes PBMS; PBMS never writes the
registry.

## 3. The identifiers that tie the two together

The systems share no foreign keys. They agree on **string codes**:

| Concept | In the registry | In PBMS | In Master Data |
|---|---|---|---|
| Programme | `g2p_rpcms_programme_enrolments.programme_code` (since 8 Dec 2026: one row per household per programme, ACTIVE or WITHDRAWN; a household may be in several) — written by the **Assign households** screen (05 Trace G), not by the form or the import. `…refugee_households.programmes` is a read-only copy; `…refugee_households.programme_code` is superseded | `g2p_program_definition.program_mnemonic`; the scope rule `[('enrolled_in', '=', code)]` | `RPCMS_PROGRAMME.value_code` |
| Benefit type | — (the registry asks PBMS, to refuse the same benefit twice) | `g2p_program_definition.rpcms_benefit_type` with `rpcms_start_date` / `rpcms_end_date` | — |
| Partner | `g2p_register_ngo_partners.functional_record_id` (`PRT-…`), and `…refugee_households.registered_by_partner` (who registered it — decides nothing) | `g2p_agency.agency_mnemonic`; its link to a programme in `g2p_agency_program_benefit_codes` | `RPCMS_PARTNER.value_code` |
| Who serves a household | **not stored** (8 Dec 2026) — **one partner per zone, across all programmes** (10 Dec 2026: registry `zone_holders` refuses a second, PBMS `zone_rivals` refuses to link one) — the programme's linked partner whose zone (`operating_zones` / `geo_lowest_level_value_id`) is the household's zone; `assignment/service.py serving()` | the same rule in `program._rpcms_serving_by_zone()` → *Served by* on results and entitlements | — |
| Household | `internal_record_id` (uuid), `functional_record_id` = ProGres ID | `beneficiary_list_details.registrant_details[].registrant_id` = registry `internal_record_id`; `g2p_refugee_eligibility_result.household_ref` = ProGres ID | — |
| Location | `geo_lowest_level_value_id` (e.g. `UG-WN-YUM-BDB-Z1`) | `g2p_refugee_location.code` | `g2p_geo_level_values.level_value_id` |
| Register | `RefugeeHousehold` | `target_registry = 'refugee_household'` | — |

A typo in any of these is not a constraint violation — it is a silent miss
(a household that no programme evaluates; a partner the gate cannot find).

## 4. The full loop, end to end

```
PBMS  1  create programme PRG-…          ─⑤─▶ Master Data: RPCMS_PROGRAMME += PRG-…
REG   2  register partner, 3 validate, 4 sign MoU      (registry only)
PBMS  5  link partner  ─②─ gate reads registry ─▶ OK ─⑤─▶ Master Data: RPCMS_PARTNER += PRT-…
REG   6  household form or CSV import → approve → ingest.
         Location must be a ZONE (form, change request and CSV all refuse coarser).
         The register row lands in NO programme
REG   6b enrol in a programme ─①─ PBMS: active? household in target area?
         ─①─ PBMS: benefit type + dates of every refugee programme
              → refused if it already holds the same benefit in overlapping dates
         → g2p_rpcms_programme_enrolments += (household, PRG-…, ACTIVE)
         (repeat for other programmes; withdraw = status WITHDRAWN + reason)
         Served by = each programme's linked partner in the household's zone (one per zone)
         (computed on every read; none is allowed — "no partner serves this location yet")
PBMS  7  run eligibility ─③─ worker SELECTs households WHERE EXISTS (ACTIVE enrolment
         in PRG-…) AND rules
         collect ─④─ bgtask + ─②─ registry ⇒ results
PBMS  8–9 cycle, assign ─③─ ─④─ ⇒ entitlements
```

## 5. Consistency and failure

* **No distributed transactions.** Each side commits on its own. Where the same
  rule is checked on both sides (`partner_blockers` exists in both
  `domain_services.py` and `rpcms_db.py`), the two copies must be kept identical
  by hand.
* **Lists in Master Data are rebuilt in full** on every publish, so they cannot
  drift — but they lag if a publish fails. A programme archived directly in SQL
  stays in the dropdown until the next publish (hourly at worst).
* **PBMS down** ⇒ the registry refuses household saves that need the programme
  check ("PBMS cannot be reached, so the programme cannot be checked. Nothing was
  saved"). A reference check that cannot run during a bulk upload is *skipped*,
  not failed; the mapping step refuses until PBMS answers.
* **Registry DB unreachable from PBMS** ⇒ `rpcms_db.connect` raises
  `UserError("Cannot reach the RPCMS registry (RPCMS_REGISTRY_DSN): …")` — the
  link wizard, the gate and result collection stop with that message.
* **Master Data unreachable** ⇒ the publish inside `create`/`write` raises the
  same kind of `UserError`, so saving a programme fails. The install hook is the
  exception: it logs and carries on.

## 6. Why it was built this way

* Each system **owns** its data and its screens (the client asked for "a real
  build", not a third application that drives both).
* PBMS **already** reads registers directly through its adapter — that is how
  upstream PBMS works — so reading the registry was the platform's own pattern,
  not a shortcut.
* The registry needs three facts from PBMS at save time (programme active,
  partner linked, location in area); a synchronous API for three lookups would
  add a service to run and secure for no gain on a single deployment.
* The cost: the two schemas are now coupled. Renaming
  `g2p_rpcms_programme_enrolments` (or its `programme_code` / `status`), or PBMS's
  `g2p_agency_program_benefit_codes`, breaks the other side silently. **11 and 12
  list what to re-check after a change.**
