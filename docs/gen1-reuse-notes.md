# Gen 1 reuse notes — ideas kept, code discarded

Phase 3, step 1. Every Gen 1 item from the Gen 1 inventory (`gen1-inventory.md`,
archived 23 Nov 2026 in `~/rpcms-docs-backup-2026-11-23.tar.gz` - Gen 1 itself
was removed on 13 Nov) checked against the
Gen 2 build.

**No Gen 1 code is copied.** Gen 1 is Odoo; the Gen 2 registry is FastAPI +
SQLAlchemy. Nothing would transfer even if the rule allowed it. What transfers
is business knowledge: which fields matter, which rules bite, and which
problems Gen 1 hit so Gen 2 does not have to rediscover them.

Read order: §1 is the valuable part — ideas we are adopting that the Gen 2 build
does **not** yet have. §2 is what Gen 1 and Gen 2 already agree on. §3 is what
is superseded.

---

## 1. Ideas worth adopting — gaps in the current Gen 2 build

These came out of reading `addons/rpcms_core` and the MOWSA modules. Each is a
real gap, not a nicety.

### 1.1 `client_event_uuid` — the offline idempotency key  ★ highest value

Gen 1's `rpcms.assistance.event` carries a **client-generated UUID with its own
`UNIQUE` constraint**, separate from the national duplicate key.

> Why it matters: a field device that queues a handover offline and retries the
> sync — because the first attempt timed out, or the app restarted, or the
> officer pressed sync twice — will send the same record more than once. The
> national duplicate key would reject the retry as a *duplicate assistance
> case*, which is wrong and alarming: it is the same handover, not a second one.
> A client-side UUID distinguishes **"this is a retry"** from **"this household
> is being served twice"**.

We are about to build exactly that offline web form. Without this, the first
flaky sync in the demo produces a false duplicate.
**Adopt into:** `AssistanceLedger` (a second UNIQUE column) and the PWA.

### 1.2 Duplicate detection has two origins, and both must be recorded

Gen 1's `rpcms.duplicate.case.detection` is a selection:
`precheck` (found before insert) or **`race` (found by the database under
concurrency)**.

> Why it matters: our design has the same two layers — the pre-check service and
> the `UNIQUE` constraint. Gen 1's insight is that **when the constraint fires,
> a referral case must still be created.** Our current code logs the pre-check
> advisory but has nowhere to put a constraint violation, so a duplicate caught
> by the race would be an error message and nothing else — no referral, no
> record, nothing for the settlement commandant.

**Adopt into:** the referral record (C4) — with a `detection` field.

### 1.3 A referral record, not an advisory string

Gen 1's `rpcms.duplicate.case` holds the attempted partner, project, list line,
operator and authentication; the conflicting event and its partner; detection
method; detected-at; a state (`open` / `reviewed` / `dismissed`); and notes.

> Our `DuplicateCheckResult.advisory` is a sentence. The workflow document asks
> for "a small referral workflow for flagged cases", and a sentence cannot be
> reviewed, assigned or closed.

**Adopt into:** C4, the referral workflow. The state machine above is a good
starting shape. Open question Q-new: who reviews, and how fast.

### 1.4 `adapter_mode` persisted on the row

Gen 1 stamps `adapter_mode` (mock vs real) on **both** `rpcms.auth.transaction`
and `rpcms.compliance.check`.

> Why it matters: our connectors return `is_mock`, but we do not persist it. Six
> months from now, looking at a 2026 authentication record, nobody can tell
> whether it came from a MOCK or from ProGres. In a system whose whole claim is
> traceability, the audit row must say which.

**Adopt into:** every row written from a connector result.

### 1.5 An authentication is consumed once

Gen 1's `rpcms.auth.transaction` has a computed `consumed` flag, set when an
assistance event references it.

> Why it matters: it stops one ProGres authentication being reused for several
> handovers. Our ledger stores `progres_auth_reference` as a free string, so the
> same reference could be pasted onto ten records and nothing would object.

**Adopt into:** the authentication record (see 1.6) — one auth, one handover.

### 1.6 Authentication as a record, not a string

Gen 1 has a real `rpcms.auth.transaction` table: ProGres id, method,
`credential_supplied` (a biometric was presented — **without storing it**),
result, timestamp, adapter mode, error message, operator, partner, project.

> Our `AssistanceLedger.progres_auth_reference` is a string on the handover.
> A separate record gives the audit trail the workflow promises, supports 1.5,
> and records failed authentications too — which a string on a successful
> handover structurally cannot.

Note `credential_supplied` as a boolean is a neat privacy pattern: it proves a
biometric was captured without retaining anything derived from it.

### 1.7 Partner-level row ownership

Gen 1 puts `rpcms_owner_partner_id` on records plus record rules, so a partner
sees only its own data.

> Why it matters: the assistance ledger is **shared across all partners**. That
> is the point, and it is also the risk — Nile Hope must not be able to read
> West Nile Relief Partners' distribution lists. We have no access-control story
> at all yet. The duplicate check must answer *"has anyone served this
> household?"* **without** disclosing who, what or how much to a competitor;
> only OPM should see the full referral.

**Adopt into:** the duplicate-check response shape and the API design.
This is a real design question, flagged as **Q16** in `DECISIONS.md`.

### 1.8 ODK ingestion — Gen 1 has it, Gen 2 does not

`Gen-1 Modules/openg2p-registry-develop/g2p_odk_importer` is a complete ODK
importer: an `odk.config` (server credentials), a JSON formatter mapping
submission JSON to registry fields, a cron with an interval, incremental sync by
`last_sync_time`, optional import by instance id, async mode, and a job status.
MOWSA extends it (`odk_client.py`) rather than reimplementing it.

> Why it matters: the workflow document says survey responses "can be brought in
> with the ODK importer" — an assumption that is **true of Gen 1 and false of
> Gen 2**. Registry 1.2 has a file-import ingestion pipeline, not an ODK
> connector. The design above is the right shape for closing that gap when the
> surveys move beyond the demo.

**Adopt as:** the design reference for survey ingestion. Not needed for the demo.

### 1.9 Partner-to-area assignment as its own record

MOWSA's `g2p.woreda.filter` links a provider to region/zone/woreda rows.

> Why it matters: this is the data the **service-point overlap check** (demo
> step 3) needs — which partner operates where. Our `NGOPartner` holds
> `operating_zones` as a string, which cannot be queried for overlaps.

**Adopt into:** step 3's overlap check — partner-area as queryable rows against
Master Data geo ids, not free text.

---

## 2. Already agreed — Gen 1 confirms the Gen 2 design

Useful as independent corroboration; nothing to change.

| Gen 1 | Gen 2 | Status |
|---|---|---|
| `UNIQUE(progres_id, assistance_type_id, cycle_id)` on the event table | `UNIQUE(household_progres_id, assistance_type, cycle_code)` on the ledger | **Same rule, independently arrived at** |
| `rpcms_core` depends on no OpenG2P module; ProGres ids are opaque strings, never registrant records | ProGres ID is an identifier only; no profile stored | Same privacy rule |
| No `g2p.entitlement`, no payments — "RPCMS records partner-delivered assistance and makes no payments" | No payments; Bridge off | Same |
| `capture_mode` (online/offline) + `sync_state` (synced/pending) | `sync_status` on the ledger | Gen 1 also distinguishes *how* it was captured — minor addition worth taking |
| Compliance checks as append-only history with reference, result, dates, officer | `NGOPartner` compliance columns + check references | Gen 2 is flatter; acceptable for the demo |
| Project: reference, partner, donor, dates, target households, planned monthly amount, state | PBMS programme + budget | Same shape; PBMS owns it in Gen 2 |

## 3. Superseded — do not carry forward

| Gen 1 | Why it does not carry | Replaced by |
|---|---|---|
| `rpcms.area` (self-referencing district→settlement→zone) | C2: locations belong to the Master Data Service | `geo_lowest_level_value_id` + Master Data |
| `rpcms.sector`, `rpcms.assistance.type` as Odoo tables | C2: sector and assistance codes belong to Master Data | Master Data attributes `SECTOR`, `ASSISTANCE_TYPE` |
| `rpcms.distribution.cycle` as a local table | Cycles belong to the PBMS programme | PBMS disbursement cycle |
| `rpcms.beneficiary.list(.line)` | PBMS owns beneficiary lists in Gen 2 | `g2p.beneficiary.list` |
| `rpcms.dashboard` (transient aggregates) | Superset is the dashboard module | Superset |
| `rpcms.progres.adapter` + `.mock` as Odoo models | Connector interfaces + real HTTP mocks | `connectors/base.py` + `dev/mocks` |
| Social Registry Odoo service (85 modules) | Gen 2's registry is FastAPI; the social-registry layer is not part of RPCMS | registry-platform 1.2 |
| The two-Odoo-services architecture, ports 8069/8070, peer-auth config, helper scripts | Gen 2 is containerised | `dev/compose/*` |
| All Odoo views, menus, security XML/CSV | Odoo-specific | staff-ui / Odoo PBMS |

## 4. What this means for the build

Six items in §1 are **gaps in work already written**. The three that affect the
demo directly:

1. **1.1 `client_event_uuid`** — needed before the offline web form, or the
   first retried sync produces a false duplicate.
2. **1.2 + 1.3 referral record with `detection`** — needed for demo step 5;
   covers C4.
3. **1.7 partner-level visibility** — a shared ledger across competing partners
   needs an answer to "who can see what", and we have none. **Q16.**

1.4 (`adapter_mode`) and 1.6 (authentication as a record) are small and improve
the audit story the demo is selling. 1.8 and 1.9 are post-demo.

**None of this requires Gen 1 to stay on disk.** Everything above is written
down here, and the backup holds the original.
