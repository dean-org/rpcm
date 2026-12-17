# RPCMS Gen 2 — decisions and open questions

`DECIDED` = settled, with the reason. `OPEN` = blocking or near-blocking, needs
an answer. `ASSUMPTION` = proceeding on this unless corrected; flagged in the demo.

---

## Decided before work started (from the brief)

| # | Decision | Reason |
|---|---|---|
| D1 | Gen 2 is a **new build**. Reuse Gen 1 *ideas*, never its code | Gen 1 registry is Odoo; Gen 2 registry is FastAPI + Postgres |
| D2 | Registry on the **1.2 line**; not `develop`, not 1.3 | Pinned by the brief |
| D3 | PBMS from repo `pbms` branch `4.0`; `pbms-connectors` `develop` pinned by SHA | `pbms-connectors` has no release branch |
| D4 | Reference clones are **read-only**, each in its own empty directory, SHA recorded | Prevents accidental edits to upstream |
| D5 | RPCMS records assistance only — **no payments** | Core design rule |
| D6 | ProGres v4 is **authentication only** (Yes/No + reference + time) | No refugee consent for data sharing |
| D7 | One **shared assistance ledger**; duplicate key = household + assistance type + cycle | Cross-partner duplicate detection |
| D8 | Assistance ledger is a **normal extension register** with a DB UNIQUE constraint | 1.2 has no append-only ACTIVITY register kind |
| D9 | All external systems are **labelled MOCK** behind a connector interface | Real connectors swap in later |
| D10 | **Fictional data only** | No real refugee data in a demo |

## Decided in Phase 0 (by me, from what the machine shows)

| # | Decision | Reason |
|---|---|---|
| D11 | Treat `~/Downloads/RPCMS-Refugee-Coordination-Demo 2.html` as the workflow source of record | `docs/rpcms-workflow.md` does not exist; the prototype's nine steps and named entities match the brief exactly |
| D12 | Phase 0 docs written to `~/openG2P/RPCM/docs/` | It is the open VSCode workspace. Moves to the Gen 2 root once Q1 is answered |
| D13 | Do not touch the running `postgres` container | It is OpenCRVS, bind-mounted to `~/open-crvs`. Unrelated to RPCMS |
| D14 | `odoo17_dev` DB, `~/odoo-dev/{odoo,venv,local-addons,custom-addons,config}` are **out of scope** | Not RPCMS; shared with other work |

## OPEN — needed to start Phase 1 / Phase 2

| # | Question | Why it matters |
|---|---|---|
| **Q1** | **Gen 2 root: `~/rpcms/` as the brief says, or `~/openG2P/RPCM/`?** | `RPCM` is your open VSCode workspace, is already a git repo (branch `main`, no commits, no remote) and is empty. `~/rpcms/` is outside it, so you would not see it in this editor without adding a folder. Everything after this depends on the answer |
| **Q2** | **Registry pin: released `1.2.1`, or the `1.2.2-rc.700` that farmer-registry `1.2` uses?** | The brief says to verify which tags exist and then ask. I will verify Docker Hub and the Helm index first and come back with what is actually published before you answer |
| **Q3** | **May I install Helm?** (~50 MB, no cluster needed) | Without it the Phase 2 Helm overlay can be written but never rendered or linted. Everything the demo must actually *run* stays on Docker Compose either way |
| **Q4** | **May I reclaim ~6.6 GB of dead Docker data** (`docker system prune` of stopped OpenCRVS/MediSync containers, dangling images, build cache)? | Disk is at 83 % with 26 GB free. The Gen 2 stack wants 10–15 GB. None of the reclaimable data is RPCMS, but the stopped OpenCRVS containers are yours and I will not remove them without a yes |
| **Q5** | Is there a real `rpcms-workflow.md` to supply? | If it exists, it outranks D11 and I will re-read before Phase 4 |

## ASSUMPTIONS to flag in the demo

| # | Assumption | Where it shows |
|---|---|---|
| A1 | No project before the MoU is signed; no budget edits after signing | Demo step 2 |
| A2 | The Self-Reliance Index formula is an illustrative placeholder, not agreed | Demo step 8 |
| A3 | ProGres v4 does not notify RPCMS when a renewal completes; the OPM officer closes the request manually | Demo step 7 |
| A4 | NGOs can onboard to UGPass as organisations with e-Seals — to be confirmed with NITA-U | Demo step 2 |

## Deferred to Phase 5 (client questions, not blocking the demo)

Partner record in Registry or PBMS `g2p.agency`; locations from Master Data
Service or PBMS admin areas; the definition of "same assistance type"/"same
cycle" across partners with different cycles; how the duplicate check behaves
offline when unsynced records are invisible; field tool choice (offline web app,
ODK, other); Self-Reliance Index formula and owner; the 18 NIMES indicators;
who approves partner beneficiary lists and flagged duplicates, and how fast.

---

# Phase 2 — decisions taken, and what they cost

## Answered by the user, 2026-11-13

| # | Question | Answer |
|---|---|---|
| Q1 | Gen 2 root | **`~/openG2P/RPCM`** — the open VSCode workspace |
| Q2 | Registry pin | **`1.2.2-rc.700`**, matching farmer-registry 1.2 |
| Q3 | Install Helm | **Yes** — installed v3.22.1 |
| Q4 | Docker cleanup | **Images + build cache only** |
| Q5 | Workflow doc | **The user will supply the real `rpcms-workflow.md`** |

## Decided by me during Phase 2, with the reason

| # | Decision | Why | Reversible? |
|---|---|---|---|
| D15 | **PBMS pinned to `4.0.0-rc.22`, not the `0.0.0-develop.22` that pbms-connectors uses** | The brief forbids unpinned `0.0.0-develop` placeholders. `4.0.0-rc.22` is the release-named build of the same `.22` line and the only published `4.x` of `openg2p-pbms-platform`. The repo's own `bump-pbms-version.sh` independently verified it in both the Helm index and Docker Hub | Yes — one script run |
| D16 | **The gate runs from a disposable clone at `dev/ref-stack/`, not from `refs/`** | `run-compose-gate.sh` creates a `.venv` inside the repo it runs from, and that path is **not** git-ignored upstream. Running it in `refs/` would dirty a reference clone | n/a |
| D17 | **Build the five gate images one at a time** | Building them in parallel reliably produced `apk` I/O errors (`isl26: IO ERROR`, truncated downloads). Sequential builds succeed every time | n/a |
| D18 | **No `HouseholdMember` register** | The brief allowed one "if needed". It would hold per-person refugee data RPCMS has no consent to hold. The demo needs household size and composition counts, which are integers on `RefugeeHousehold`. A consent question before a schema question | Yes, but it is a policy call |
| D19 | **The duplicate key uses a denormalised `household_progres_id`, not a foreign key** | The check must work across partners without a join, and the ProGres ID is the one identifier every partner shares | Yes |
| D20 | **The UNIQUE constraint sits on the register table only — not on history or intake-form tables** | History necessarily repeats the key across versions; two officers may legitimately hold competing DRAFTS, resolved when one is approved | Yes |
| D21 | **`SelfRelianceSurvey` reuses `HouseholdSummaries` in the PBMS adapters** | Summary rows are keyed by `beneficiary_list_id`, and a list belongs to exactly one register, so the two registers cannot collide | Yes |
| D22 | **The mocks are real HTTP services, not in-process fakes** | An in-process fake proves nothing about serialisation, timeouts or error handling. Real services exercise the connector classes properly, and can be made to fail on demand | n/a |
| D23 | **PBMS runs with `G2P_BRIDGE_BASE_URL` pointed at `http://bridge-disabled.invalid`** | RPCMS makes no payments, so the stack must work with Bridge absent. A deliberately unreachable URL makes any disbursement attempt fail loudly instead of appearing to succeed | Yes |
| D24 | **PBMS gets its own non-superuser role `pbms_user`** | Odoo refuses to start as `postgres`: "Using the database user 'postgres' is a security risk, aborting" | n/a |

## Facts established in Phase 2 that settle earlier open items

| Item | Settled |
|---|---|
| "Tell me which repo/chart you need for Master Data Service, AWE, Keycloak" | **None.** The gate compose supplies `master-data-api:1.1.3`, `openg2p-awe:1.2.2`, `keycloak:24.0`, MinIO, id-generator, partner-management and consent-manager as published images |
| "On 1.2 there is no append-only ACTIVITY register kind" | **Confirmed.** The ledger is a normal register plus a DB `UNIQUE` constraint plus a pre-check service |
| "registrant-authentication provider/adapter model exists on 1.2" | **Confirmed and better than expected.** `g2p_register_definitions` carries `requires_registrant_authentication`, `registrant_authentication_validity_days` and `registrant_re_auth_warning_days_before` — a native hook for ProGres auth and for the re-auth warning window |
| "Compose files exist only in registry-platform/functional-testing/docker; PBMS has none" | **Confirmed.** `dev/compose/docker-compose.pbms.yaml` is ours, written from the chart values and the images' own entrypoint scripts |

## New open questions raised BY the work

| # | Question | Why it now matters |
|---|---|---|
| **Q6** | **What is the national assistance-type vocabulary?** | The duplicate rule compares `assistance_type` strings. If two partners spell cash-for-food differently the rule silently stops working. The demo uses a 7-value placeholder enum |
| **Q7** | **What is a "cycle" when partners run different ones?** | The demo uses a calendar month (`2026-03`). A partner on a quarterly cycle would never collide with a monthly one, so duplicates would pass |
| **Q8** | **Is a clean duplicate-check result acceptable while unsynced records exist?** | The check can only see synced rows. It currently returns the result plus a count of unsynced records and marks it PROVISIONAL. Someone must decide whether a field officer may hand over on a provisional pass |
| **Q9** | **Disk.** Free space went 27 GB -> ~17 GB bringing up two stacks | Phase 4 adds seed data and possibly Superset. Worth deciding whether to keep the reference gate stack running or tear it down between sessions |

---

# The real workflow document — what it changes (2026-11-13)

Source: `docs/RPCMS on OpenG2P Gen 2 Build Understanding and Workflow.docx`,
supplied by the user. Extracted to `docs/rpcms-workflow.md` for grep/diff.
**This supersedes D11** (the demo HTML as source of record); the HTML remains a
faithful illustration of the same nine steps and stays useful for Phase 4.

## It confirms the build so far

The nine steps, the entities (Mary Poni / UGA-00423318, Nile Hope Uganda,
PRJ-BDB-2026-022, AMP-UG-2026-00731, DST-NHU-0305-00214, index 31 → 54) and all
six design rules match what has been built. The NGO partner register belongs in
**Registry** (as built), and the assistance activity log belongs in **Registry**
(as built).

## Three things it CHANGES

| # | What the doc says | What I built | Action |
|---|---|---|---|
| **C1** | Step 5's main module is **PBMS rules**: "eligibility and duplicate rule" is PBMS's responsibility. Step 6: "PBMS field agent and **the assistance activity log in Registry**" | The ledger **and** `DuplicateAssistanceCheckService` both sit in `rpcms-registry` | **Split them.** The table and its `UNIQUE` constraint must stay with the data in Registry — a constraint cannot live in another service. The *rule* moves to PBMS as a `g2p.eligibility.rule.definition` that calls a Registry duplicate-check endpoint. Registry keeps the backstop; PBMS owns the decision |
| **C2** | **Master Data Service** owns "settlement and zone hierarchy, service points, **sector and assistance codes**" | `settlement`/`zone` are plain strings on `RefugeeHousehold`; `AssistanceTypeEnum` is a Python enum in the extension | Point them at Master Data. `master-data-api:1.1.3` already runs in the gate stack. This also gives **Q6** (the national assistance-type vocabulary) a home: it is Master Data, not an enum in our code |
| **C3** | PBMS owns **entitlements**; step 4: "PBMS supplies the approved entitlement for that household" | I avoided entitlement entirely, treating it as too close to payment | **Entitlement is in scope.** The doc separates entitlement (the approved amount) from disbursement (the payment). Verified in PBMS 4.0: `entitlement_worker` and `entitlement_summary_worker` are separate Celery tasks from `disbursement_*`, so the entitlement path runs without Bridge. **D23 (Bridge off) stands and is now confirmed correct** |

**C1 superseded (17 Dec 2026).** The shared assistance ledger is retired. One
partner serves a zone and households are registered to zone level, so two
partners never serve one household and a cross-partner ledger had nothing left
to catch; nothing in the flow wrote to it either. Double-dipping is now guarded
inside PBMS: no two cycles of one programme may cover the same days, and one
person gets one share per cycle (a member who moved household after the first
household started distributing gets none in the second; **Mark distributed**
refuses a second handover). The programme's *delivered* figure is summed from
PBMS's distribution lines. The ledger and referral tables and models are kept,
dormant; their register definitions are deleted, and the PBMS
`CrossPartnerDuplicateRule` and the registry's `DuplicateAssistanceCheckService`
are removed.

## Smaller gaps it reveals

| | Gap | Where |
|---|---|---|
| C4 | A **referral workflow** for flagged duplicates ("a small referral workflow for flagged cases") — I have an advisory string, not a referral record | Phase 4, step 5 |
| C5 | The NGO Bureau check must also verify **the operating area is covered** ("and that Yumbe is covered") — my mock only checks permit validity | `dev/mocks` + step 1 |
| C6 | The MoU may attach to **the programme or the partner record**; I put it on the partner | Acceptable per the doc; no change |
| C7 | **Superset** is the named dashboard module | Phase 4, step 9 — not yet built |

## Answer to the doc's own §9 question

> "Gen 2 version: confirm that the features we rely on (field agent,
> notifications, ODK importer, cross-programme rules) exist in the target release."

**Verified against the pinned releases. Two of the four do not exist.**

| Feature | Present? | Evidence |
|---|---|---|
| **Field agent** | **NO** | Zero matches for `field.agent` in `pbms` 4.0 or `pbms-connectors`. Offline field capture is a **custom build** |
| **Notifications** | **YES** | `openg2p_registry_core/helpers/notification.py`, wired into the registry Celery worker; PBMS carries 3 `ir_cron` jobs |
| **ODK importer** | **NO** | The only "odk" hits were base64 noise in lock files and theme SQL. **But** a real file-import ingestion pipeline exists on registry 1.2: `g2p_registry_import_file_configuration`, `import_file_process_queue`/`_log`, `ingestion_configuration`, `ingestion_pipeline`, staff-UI import-file screens and a partner-api ingestion endpoint. ODK exports CSV, so this is the practical path — an **ODK-shaped CSV import**, not an ODK connector |
| **Cross-programme rules** | **PARTLY** | PBMS 4.0 has `g2p.eligibility.rule.definition`, `g2p.entitlement.rule.definition`, `g2p.priority.rule.definition`. The rule engine exists and is where C1's duplicate rule belongs. Whether a rule can express a *cross-partner* condition out of the box is **not yet proven** and is the first thing to test in Phase 4 |

## Open questions: the doc agrees with mine

The doc's own "Points to clarify" and "Other open points" match Q6, Q7, Q8 and
the Phase 5 list almost exactly — assistance type and cycle definitions, offline
duplicate visibility, field-tool choice, the Self-Reliance Index formula and the
18 NIMES indicators, who approves beneficiary lists and flagged cases. It adds:

| # | New question from the doc |
|---|---|
| Q10 | Do URSB and the NGO Bureau offer a callable interface at all, or must an officer check manually first? |
| Q11 | Does RPCMS **generate** the MoU, or only receive the signed copy? |
| Q12 | Which identifier links an RPCMS project to its AMP record, and is AMP read-only or two-way? |
| Q13 | What counts as an overlap — same service point, same zone, or a distance? Who resolves it? |
| Q14 | What evidence is required at handover: GPS only, photo, or signature? |
| Q15 | What happens if ProGres cannot be reached at the distribution point? *(The connector already answers `UNAVAILABLE` rather than a silent YES; the **policy** — may the officer hand over anyway? — is the client's call)* |

## Operational note

**The machine rebooted on 2026-11-13 at ~14:01.** Both the reference gate stack
and PBMS went down because they had no restart policy; only the mocks survived.
Fixed: PBMS services now carry `restart: unless-stopped`, and `dev/up.sh`
brings everything back (`dev/up.sh [all|mocks|pbms|registry]`). PBMS recovered
in 10 seconds with its volumes intact. The gate stack must be restarted
explicitly because its compose file is upstream's and is not edited.

## PBMS decides budget; the registry decides eligibility

The registry does not allocate programme money and PBMS does not know who is
eligible. The registry asks PBMS for an allocation per zone; PBMS refuses to
over-allocate a programme. The registry then applies the duplicate rule per
household. Neither can be bypassed by the other.

A partner must be COMPLIANT **and** hold a SIGNED MoU before any programme
money is planned for it. Verification failure does not block the partner's
registration — a NON_COMPLIANT record is still worth having — but it does
block distribution.

Per-household amounts round **down** to whole shillings, so the sum of a
zone's households can never exceed that zone's allocation. The remainder stays
with the programme.

Still no payments. These are coordination figures: partners deliver assistance
through their own channels and RPCMS records that it happened.
