# RPCMS — Knowledge Transfer

This set explains the whole system as it stands on **24 November 2026**: what
every module and file is for, how they find each other, which container runs
what, which database holds what, and — section by section — what actually
executes when someone presses a button.

It is written the way a debugger sees the system: entry point first, then the
call path, then the table that changes. When a section says *"this runs in the
celery container"*, that is where its log lines are.

**Root of everything:** the folder you cloned. Every path below is relative to it.

---

## Reading order

| # | Document | Read it to learn |
|---|---|---|
| 01 | [System overview](01-system-overview.md) | What RPCMS is, the client's rules, the two OpenG2P products, the nine steps, and **where execution starts** |
| 02 | [Containers, networks and `run.sh`](02-runtime-containers-and-run-sh.md) | Every container, port, image and volume; what `run.sh` does line by line |
| 03 | [Databases](03-databases.md) | Both Postgres servers, every database, every RPCMS table, the three-table register pattern |
| 04 | [Registry extension — module by module](04-registry-extension.md) | Every file in `refugee-extension/` and **how the platform finds it by name** |
| 05 | [Registry — execution traces](05-registry-traces.md) | Boot, partner registration, approval, ingest, MoU signing, household registration, bulk import, **enrolling households in programmes — several each, never the same benefit twice, withdrawn with a reason (the partners serving them follow from the zone)** — step by step |
| 06 | [PBMS — module by module](06-pbms.md) | Our PBMS fork: five Odoo addons (the fifth, `g2p_beneficiary_authentication`, is in 13), the registry adapter, the images |
| 07 | [PBMS — execution traces](07-pbms-traces.md) | AMP commitments, programme creation, partner linking, eligibility, cycles, entitlements, what was delivered — step by step |
| 08 | [How the registry and PBMS are connected](08-registry-pbms-integration.md) | Every cross-system read and write, with the env var and the file that does it |
| 09 | [The staff UI overlay](09-staff-ui-overlay.md) | How the RPCMS import screens are built into the platform UI, and the auth chain |
| 10 | [Mocks](10-mocks.md) | The six mocked external systems, their data files and fault switches (BIMS and the scanner, behind eSignet, are in 13) |
| 11 | [Tests, scripts, pins, Helm](11-tests-tooling-pins.md) | What each test guards, every script, version pinning |
| 12 | [Debugging playbook](12-debugging-playbook.md) | Symptom → where to look; logs; SQL; and **every inconsistency found while writing this** |
| 13 | [Biometric authentication at distribution](13-biometric-distribution-esignet.md) | eSignet 1.8.0 + MOCK BIMS + MOCK scanner; the reusable OIDC addon; who receives a programme's aid (household or per person); Not verified → Verified → Distributed, with a receipt; the plugin seams |

## What else exists, and when to read it

| Document | Status |
|---|---|
| `docs/HANDOVER.md` | The short orientation, plus §7 "Gotchas" — **the traps that cost real time**. This KT does not repeat them; it links to them |
| `refugee-registry/docs/DEMO_GUIDE.md` | The authoritative **demo script**: what to click, in order, for a live demonstration |
| `docs/WORKLOG.md` | Chronological history: *why* things are the way they are. Entries before 17 Nov describe retired designs |
| `docs/DECISIONS.md` | Decisions D1–D24, assumptions A1–A4 and the questions labelled C1–C7. **D18 is reversed** (there is now a HouseholdMember register), and anything it says about the console or a mock PBMS is superseded |
| `docs/PINS.md` | Every pinned version and the SHA of every reference clone |
| `docs/gen1-reuse-notes.md` | Ideas taken from Gen 1. Cited by the ledger and referral models |
| `docs/rpcms-workflow.md` + the `.docx` | The client's requirement document (the `.docx` is the source of record) |
| `refugee-registry/ui/README.md` | The UI overlay's own notes |

## Three facts that save the most time

1. **Nothing is in git.** `main` has no commits. The files on disk are the only
   copy. Never `docker volume prune` — the registry database lives in an
   anonymous volume (02, §Volumes).
2. **The platform finds our code by name, not by import.** It imports
   `openg2p_registry_extensions.register_domain.models` and looks up
   `G2PRegister<Mnemonic>`. A misspelt class is not a startup error; it fails
   much later (04, §How the platform finds the extension).
3. **Approval and ingestion are asynchronous and happen in different
   containers.** Approving a submission in the UI does not write the register;
   celery beat finds it up to 20 s later and the celery *worker* writes it
   (05, Trace C).
