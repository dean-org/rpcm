# RPCMS — handover

Written for the next assistant picking this up cold. Read this, then
`refugee-registry/docs/DEMO_GUIDE.md`.

**For the full, file-by-file explanation** — every module, container, database,
and step-by-step execution traces — read the knowledge-transfer set in
**`docs/kt/`**, starting at `docs/kt/00-INDEX.md` (written 23 Nov 2026).

Written **19 November 2026**, describing work up to the evening of the 18th,
and revised the same day after the tree was cleaned up (§2).
The user runs commands between sessions, so **check the live system before
relying on any state described here** — the code and the traps will still be
right, the row counts may not.

---

## 1. What this is

**RPCMS** — Refugee Partnership Coordination & Monitoring System, for Uganda's
Office of the Prime Minister, Department of Refugees. It coordinates the NGO
partners working in refugee settlements, records the assistance they deliver,
and stops the same household being served twice.

It is built on **OpenG2P Gen 2**: two real OpenG2P products, extended, not
replaced.

| | |
|---|---|
| **Registry** (platform 1.2.2-rc.700) | partners, households, members |
| **PBMS** (4.0.0-rc.22) | programmes, eligibility, cycles, entitlements |

PBMS's **Base Registry** offers one register, *Refugee Household*. Upstream's
farmer, household and disability registers were removed from the fork (enum,
models, views and menus) - RPCMS is a refugee system, and offering registers
with no data behind them only invited someone to pick one.

### The rules the client set. Do not quietly break them.

1. **RPCMS records assistance. It never pays.** PBMS computes entitlements and
   RPCMS records them; no disbursement list is ever approved, and G2P Bridge is
   deliberately unreachable.
2. **ProGres v4 is authentication only** — Yes/No, a reference and a time. No
   name, photo, date of birth or case history is ever copied from it. Refugees
   have not consented to their ProGres data being shared.
3. ~~One shared assistance ledger across partners~~ — **retired 17 Dec 2026**
   (DECISIONS C1). One partner serves a zone and households are registered to
   zone level, so a cross-partner ledger had nothing left to catch. PBMS guards
   double-dipping itself: no two cycles of one programme cover the same days,
   and one person gets one share per cycle. The ledger tables stay, dormant.
4. **Field work is offline-capable; ProGres authentication needs a connection.**
5. **Gen 2 is a new build.** Reuse ideas from Gen 1 / MOWSA, never its code.
6. **`refs/` is read-only.** Clones of upstream for reference. Never edit them.
7. **Pin exact versions.** No `0.0.0-develop` placeholders.
8. **Fictional data only.** No real refugee, NGO, registration or permit.

---

## 2. Where everything is

Root is the folder you cloned.

| Path | What |
|---|---|
| **`refugee-registry/`** | **The deliverable.** Registry extension, mocks, compose files, `run.sh`, demo guide |
| `refugee-registry/refugee-extension/` | The registry domain package (registers, services, form metadata) |
| `refugee-registry/refugee-extension/src/.../bulk_import/` | **CSV household import**: the contract and its two offline pre-checks, three staging tables, the sequential ProGres pass, submission through the platform's own intake service, and the HTTP endpoints |
| `refugee-registry/scripts/` | `generate_register_metadata.py` (forms + translations), `demo_seed.py`, `reset_demo.py`, `bulk_import.py` (the import CLI) |
| `refugee-registry/ui/` | **The staff UI overlay**: the RPCMS import screens, laid over the platform's staff portal UI by `./run.sh ui`. Read `ui/README.md` first - FOUR upstream files are replaced: the two menus, `Header.tsx`, and (9 Dec 2026) the export-list route, so the register's **Export → Download** works (the platform's link pointed at `minio:9000`, unreachable from a browser) |
| `refugee-registry/seed/master_data.sql` | Locations and code lists |
| `refugee-registry/mocks/` | ProGres v4, URSB, NGO Bureau, UGPass + their data files |
| **`rpcms-pbms/`** | **Our fork of pbms-connectors.** The PBMS Odoo addon and the registry adapter |
| `rpcms-pbms/odoo/g2p_refugee_programme/` | **The PBMS addon**: programmes, guards on PBMS's rule tabs, partner gate, cycle end and close, results, distribution |
| `refs/` | **READ-ONLY** upstream clones: `registry-platform`, `pbms`, `pbms-connectors` |
| `docs/` | Project-level docs (see §6 — some are stale) |
| **`dev/ref-stack/registry-platform/`** | **REQUIRED.** The platform checkout `run.sh` boots the stack from (`PLATFORM_DIR`). Fetched by `./setup.sh` at the pinned SHA, with one patch (`patches/`) publishing Keycloak on :8080. Not in git |
| `dev/` | Holds **only** `ref-stack` above. The older three-stack dev setup that used to live here is gone |

That is the whole tree: **five directories and this file.** If a document,
a WORKLOG entry or a comment points you at `crop-registry/`, `rpcms-registry/`,
`rpcms-demo/`, `refs/farmer-registry/`, `dev/up.sh`, `dev/mocks/`, `dev/seed/`
or `docs/RUNNING.md`, it is describing the tree before the **19 November
cleanup**. All of those were deleted (502M → 158M), together with the retired
`rpcms-*` containers and images (~5.9GB). Nothing that runs referenced them;
the only path that mattered was `dev/ref-stack/registry-platform`, which stays.

The **code** is in git. The **data** is not: the databases live only in Docker
volumes on the machine that runs them, which is why §7's Docker warnings matter.
A new machine is set up with `./setup.sh` (see [SETUP.md](SETUP.md)); `refs/` and
`dev/` are fetched, not committed.

---

## 3. How it fits together

Each of the nine steps happens in the system that owns it, on that system's own
screens. There is no separate RPCMS application (there was one, on :18200; it
was retired — see §5).

```
   REGISTRY  :3000                                PBMS (Odoo)  :18069
   ─────────────────────────                      ──────────────────────────
   2 Register NGO partner   (intake form)         1 Create programme
   3 Validate NGO           (approve submission)  5 Link partner       (gated)
   (4 Sign MoU — paused)                          7 Enrolment cycle → list → Approvals
   6 Register households    (+ members)           8 Disbursement cycle (with an end)
                                                  9 Its list → Approvals → Distribution
          │                                                │
          │◄── PBMS reads households (refugee_household adapter, celery) ──┤
          ├─── registry reads programmes, partner links, target areas ────►│
          └──────────────►  Master Data  ◄────────────────┘
                 locations, code lists; PBMS publishes the
                 programme and partner lists the household form uses
```

Both sides read each other's database directly, read-only. The only cross-system
write is PBMS publishing its programme and linked-partner lists into Master Data
as the attributes `RPCMS_PROGRAMME` and `RPCMS_PARTNER`.

**PBMS decides eligibility and computes entitlements**, in its own celery
worker, reading the registry through the adapter. The addon creates the work,
waits, and reads the result back; it never evaluates a rule to decide.

---

## 4. Running it

On a new machine, follow [SETUP.md](SETUP.md) first (`./setup.sh`, then the
`/etc/hosts` line). After that:

```bash
cd refugee-registry
./run.sh              # everything, ~70s when previously stopped
./run.sh demo-seed    # demo dataset (idempotent, non-destructive)
./run.sh status       # what is running, and the URLs
./run.sh stop         # stop everything, keep data
./run.sh test         # registry suite inside the registry image (238 passed, 6 skipped on 23 Nov)
```

| URL | |
|---|---|
| http://localhost:3000 | Registry staff UI — `admin` / `admin` |
| http://localhost:18069/web | PBMS (Odoo) — `admin` / `admin`, menu **Programs** |
| :18082 / :18070 | registry and PBMS staff APIs (`/docs`) |
| :18101–18104 | the four mocks |
| :15432 / :15433 | Postgres: registry+MasterData+AWE / PBMS |

Browser login on :3000 needs one `/etc/hosts` line (`127.0.0.1 keycloak`) —
`run.sh status` warns if it is missing.

Resetting: `./run.sh reset-demo` (dry run) / `--yes`. Stale approval tasks only:
`./run.sh reset-demo --orphans [--yes]`.

---

## 5. Where we stand

**Done and verified end to end**, through the real browser, not just the API:
all nine steps, the partner gate, eligibility with rule edits and re-runs
without duplicates, cycles, entitlements, and the validators.

**Distribution with biometric verification** (branch `abhay_develop`; built 3
Dec 2026, made per person 10 Dec 2026). A programme says **who receives it**:
the whole household (one amount, the head collects) or a group in it -
children, adults, female / male members, the elderly, everyone - with an
amount per eligible person that PBMS multiplies by the household's count. On
the active cycle, **Distribution** lists one row per person to receive a
share: Not verified → **Verify** (fingerprint or face through the **real
eSignet 1.8.0**, matched by a **MOCK UNHCR BIMS** against the collector's own
ProGres ID; a child's share is collected and verified by an adult of the
household) → **Mark distributed** → Distributed, with a numbered A5 **receipt**
(`RCPT-2026-…`). Opt-in: `./run.sh esignet`. Everything about it:
`docs/kt/13-biometric-distribution-esignet.md`.

**PBMS run the way play.openg2p.org runs it** (branch `develop`, 18 Dec 2026;
module `17.0.1.0.6`). The client's senior asked for PBMS to look and work like
OpenG2P's own demo. So: the **MuK theme** (left apps bar, #243742 / #5D8DA8) in
place of our black bar; the programme form uses PBMS's own tabs (**Eligibility
Rules**, **Entitlement Rules**, workflows) with our Funding, Refugee, Budget,
*Partners* and read-only *Household results* added; and the flow is PBMS's
standard one — *Enrolment Cycles › Create New Cycle* → list → *Approvals*, then
*Disbursement Cycles › Create New Cycle* (with a cycle end) → list →
*Approvals* → **Distribution**. Our Run / Refresh / Approve eligibility
buttons, the rule builder, the *Cycles & entitlements* tab and the cycle's
Activate / Assign buttons are gone. Rules the addon still enforces on PBMS's
tabs: rule 1 (*households assigned to this programme*) is locked and every
other rule narrows it; one entitlement rule per programme, whose **quantity is
the amount per household** and whose **multiplier is who receives it**;
defaults are created once and never overwritten. A refugee disbursement list
may now be approved but **never pays**: its envelope status is forced to
`not_applicable`. Two gaps the play flow exposed were fixed too: PBMS's cycle
*View* screen failed because its staff-API settings were never set (the addon
now fills them once), and its *Beneficiaries* tab was empty for our register
(the fork's registry addon now places the search there). Approvers need the
*Enrolment Approval* / *Disbursement Approval* groups to see the *Approvals*
queue. Applying it to a running stack needs `./run.sh pbms` (the upgrade) and a
demo reset + seed; until a cycle's list is approved it shows *Awaiting
approval*.

Two things were built and then **retired** — do not resurrect them without
reading why:

* **The mock PBMS** (`:18105`). Replaced by the real PBMS.
* **The RPCMS console** (`refugee-pbms/`, `:18200`). A standalone FastAPI + HTML
  app that drove the whole 9-step flow. It worked, but the client asked for "a
  real build", so every step moved into the product that owns it. Its data was
  migrated into PBMS and the code, image and database were deleted.

**State as of the last session** (verify, do not trust): 3 partners, 24
households — 14 across `PRG-2026-001` (complete: 5 of 8 eligible, the November
2026 disbursement cycle approved and open for distribution, UGX 750,000 assigned) and `PRG-2026-002` (ready for eligibility), plus 10 seeded
deliberately unassigned for the Assign households screen — and two AMP records,
`AMP-UG-2026-00731` and `-00732`, one funding each programme. Since 8 Dec 2026
`./run.sh demo-seed` adds `PRG-2026-003` (school support, 3 households also in
`PRG-2026-001`), `PRG-2026-004` (elderly support, 2 `PRG-2026-001` households too, each with a
member aged 60+) and `PRG-2026-005` (Yumbe food, empty: enrolling a `PRG-2026-001`
household is refused as the same benefit twice). That state is not verified on
the live stack.

**Bulk household import (CSV)** was added on 20 November 2026 at management's
request. The gates, in order:

1. **the shape** - is it a CSV at all: UTF-8, one header row, no blank or
   duplicate header, at least one data row. **Any column names are accepted**:
   a partner uploads the spreadsheet it already has;
2. **the mapping** - each field of the intake form is pointed at one of the
   file's columns (suggested from names and labels, reused outright for a
   header row matched before), and only then is every row checked against what
   the FORM declares - required, allowed values, pattern and its message. The
   target fields are read from `g2p_register_sections.section_ui_schema`, so
   the import has no column list of its own: add a field to the form and it
   becomes mappable. Errors name the **file's own column**;
3. **reference checks** - the location is real **and is a zone** (the full
   address, down to the 4th level, since 8 Dec 2026), no person's ProGres ID is
   already registered or already waiting for approval. One query for the whole
   batch. A missing or coarse location is shown against its line on the upload
   screen;
4. **ProGres v4** - one household at a time, in file order, and within it one
   **person** at a time: a NO for the head marks the household refused; a NO
   for anyone else leaves that person out; either way the file carries on.

**Since 8 Dec 2026 every person has their own ProGres ID**, a column of the
file and of the form's members table. A file groups its lines by a
**household column**: since 10 Dec 2026 a **temporary label of the officer's
own** — `HH-1`, `HH-2`, … — the same on each of the household's lines (matched
without regard to case; a member's ProGres ID, the old rule, still works). It
only groups the lines and is never stored. A person with no ID is left out and their line says so; a
head with no ID refuses the household. The household is then issued its own
ID, **HH-<year>-<number>**, and carries its head's ProGres ID as `progres_id`
(the ledger and PBMS key on it). Households registered before keep their old
reference, which is the head's ProGres ID. Sample files in the new format:
`docs/demo_household_csv/` (five clean batches of 6–10 households and one
that fails on purpose; see its `README.md`).

Only households that pass all of it are submitted, and they go through the
platform's own intake service, so the approval queue still applies.
**Verified live end to end**, including SUBMITTED.

**The programme step is gone from the import** (24 November 2026). There used
to be a fourth gate between the reference checks and ProGres: a programme and a
registering partner chosen once for the whole upload. It was moved out, because
one file is routinely split between several partners by location and the
decision is often taken days later. A household now reaches the register with
both fields empty and is assigned afterwards - see **Assignment**, below.
Removed with it: `map_programme`, `programmes`, `_target_area`, the `MAPPED`
batch state, the batch's `programme_code`/`registered_by_partner` columns,
`POST /batches/{id}/programme`, `GET /programmes`, the `ProgrammeMapper`
component and `./run.sh import map`.

**Approving is on the import screen** (25 November 2026). A submitted household
is an intake submission, not a register row, so the assignment screen could not
see it and a finished import looked like it had done nothing. *Approve and
register* takes the approval decision there, through the platform's own approval
service with the officer's own token: the gate is unchanged and AWE still records
who approved, but they no longer have to find the same submissions again in
Tasks. The counts are read from the platform's submission table on every request,
so a submission approved from Tasks shows on the import screen too. The CLI
refuses to approve on purpose — an approval is recorded against a person.

**Assignment** (24 November 2026; reshaped twice on 8 December 2026) is what
used to live on the import screen, taken over the **register** instead. OPM
chooses **only the programme**, and **a household may be in several**:

* a household is **enrolled** in a programme - one row per household per
  programme in `g2p_rpcms_programme_enrolments` (`ACTIVE` or `WITHDRAWN`). A
  family can get school support for its children *and* an elderly pension for
  its grandmother at the same time;
* **never the same benefit twice.** Enrolling is refused when the household is
  already in another programme with the **same benefit type** (PBMS's
  `rpcms_benefit_type`) **and dates that overlap** - *"already receives cash for
  food under PRG-2026-001 (2026-01-01 to 2026-12-31)"*. Different benefits, or
  the same benefit in a later period, are allowed. The terms are read from PBMS
  for every refugee programme, so if PBMS is down enrolling is refused rather
  than guessed;
* **leaving is a withdrawal, with a reason.** The enrolment is ended, not
  deleted: who, when and why stay on the row and in the trail, and the
  household stays in its other programmes. It may be enrolled again later (a
  partial unique index allows one ACTIVE row per household and programme);
* the pool is every ACTIVE household; *Only households in no programme yet*
  narrows it. Choosing a programme lists only the households **inside its
  target area** and **not already in it**, counts the rest, and marks any that
  would get the same benefit twice;
* **nobody chooses a partner.** A household is served, under each of its
  programmes, by the partner PBMS has **linked to that programme** that works
  in **its zone**. **One partner per zone, across all programmes** (10 Dec 2026,
  OPM): the registry refuses a second partner in a taken zone, on registration
  and on a change request, and PBMS refuses to link a partner whose zone another
  registry partner also works in. Two partners left in one zone from before the
  rule show as a red **clash** to fix, not as a shared zone. A household no
  partner serves yet is still enrolled, shows *No partner serves this location
  yet*, and waits for one;
* it is **worked out, not stored**: link a partner in PBMS, or unlink one, and
  who serves whom changes at once, with nothing reassigned. Unlinking is no
  longer refused while the partner serves households; PBMS says who still
  serves that zone, or that nobody does. Each assistance record still names
  the partner who actually delivered, so history does not move;
* `registered_by_partner` on the household now only records who registered it
  (old households keep their value). Nothing sets it any more.

**Where it is read.** The household's `programmes` column is a read-only,
comma-joined copy of its ACTIVE enrolments, for the record and the list; the
enrolments table is the truth. The old `programme_code` column is **kept but
superseded**: the registry's startup copies it into the enrolments table once
(guarded, so a withdrawal is never undone) and nothing reads or writes it after
that. PBMS selects a programme's households through the enrolments: the scope
rule is now `[('enrolled_in', '=', <code>)]`, a SQLAlchemy comparator on the
adapter model that becomes an `EXISTS` on the enrolments table, so the stock
domain compiler is unchanged. Module migration `17.0.1.0.3` rewrites old
`programme_code` scope rules (only the `-SCOPE`/`-ENT` ones; a hand-made rule is
left alone). A programme's *delivered* figure is the sum of its own distribution
lines marked *Distributed* (since 17 Dec 2026; it used to read the retired
ledger).

**Members aged 60+** (`number_of_elderly_members`) is worked out with the other
counts and offered as a PBMS rule field, so a pension programme can say
`number_of_elderly_members >= 1` the way a school programme says
`number_of_children >= 1`. Benefit type `ELDERLY_SUPPORT` *Elderly Support
(Pension)* was added (PBMS's own type for it is `CASH_DIGITAL`).

**A move can still be refused.** A change request that moves a household checks
every programme it is ACTIVE in that is still running; if the new zone is
outside one's target area the change is refused with *"Withdraw it from … on the
Assign households screen first"*.

It is at `/en/rpcms-assign/programme`, in the register's ⋯ menu under **Assign
households**, with two modes - *Enrol households* and *Enrolled · withdraw* - as
an API at `/rpcms-assignment/*` (`assign-programme`, `withdraw-programme`) and
as `./run.sh assign` (`to-programme`, `enrolled`, `withdraw`). The partner
screen (`/rpcms-assign/partner`) and its `assign-partner` route are gone. The
register is written in place - this is OPM recording a decision *about* a
household, not a correction of what the household told us, so it does not go
through the change-request machinery that exists to protect the household's own
data. Every enrolment and withdrawal is logged in `g2p_rpcms_assignments`
(withdrawal: previous value the programme, new value empty, note the reason),
with the partners serving the household at that moment.

**Every partner and every household has a full address, down to the zone**
(8 Dec 2026) - region › district › settlement › zone, the 4th level. That is
what makes "same zone" an exact match instead of a guess about whether "West
Nile" covers "Bidibidi". Held by `register_domain/services/full_address.py` and
asked by both domain services on every section save, change request and
submission; the forms' location widget is required, so it keeps back a value
until every level is picked; the **CSV import refuses a line whose location is
not a zone code**, or is empty, and says so on the upload screen. Records made
before the rule keep their address; the assignment screen flags a household
whose address stops short of the zone and refuses to assign it until the zone
is recorded (a change request), and a partner recorded above a zone serves
nobody. `./run.sh demo-seed` moves the records **it** made to their zones. One
partner works in **one zone** (the form has one location); a partner working in
several zones is not modelled.

The location filter looks **down**: a settlement shows every zone's households.
(Until 8 Dec 2026 it also looked up, for households recorded coarsely.)

**Verified live**: ten seeded unassigned households split between two partners
by location, then registered under a programme, with the two recorded only at
district level correctly refused as outside its target area. PBMS saw the new
households immediately (`rpcms_household_count` 8 → 13).

**There are screens for it in the staff UI**, under **Import from file** -
both where that appears: the **Create new submission** button on
`/intake-form/refugeehousehold`, and the register's ⋯ menu on
`/register/refugeehousehold`. Also directly at `/en/rpcms-import`. They are built from
`refugee-registry/ui/` by `./run.sh ui` - see that README. The same service is
also an API (`/rpcms-household-import/*`, in the staff API's own `/docs`) and
`./run.sh import`. The platform's own Import button drives
`import_file_process_worker`, which cannot meet the requirement - see
`bulk_import/service.py` for why.

**The AMP section** (24 November 2026) is where a programme's money now comes
from. PBMS › **AMP** is a list of donor commitments — reference, donor,
commitment, status — and a record opened from it shows what the programme
drawing on it has assigned and what the distribution desk has marked as delivered. The
form asks two things: a donor name (typed — OPM has no donor list and a new
donor can appear at any time) and an amount. `AMP-UG-<year>-NNNNN` is generated
on save.

A programme picks one **committed** record in its *Funding* group, which sets
its donor, and types the **amount allocated to this programme** - its share of
that record. **Since 8 Dec 2026 one record may fund several programmes**, each
taking a share, and together they can never take more than the commitment
(`program._check_rpcms_amp_share`); the form shows what is still available as
the amount is typed, and the dropdown offers only records with money left.
Until then one record funded exactly one programme, which took the whole
commitment, enforced by a UNIQUE index that migration `17.0.1.0.2` drops. A
programme with no AMP record does not get past step 1.

It was built from `docs/proposals/amp-pbms-mock.html`, which the client signed
off first; keep that page as the record of what was agreed. **Verified live**
over JSON-RPC: the generated reference, the budget following the commitment,
and every refusal (a second programme on one record, a draft record, a budget
above the commitment, deleting or closing a record in use). The real AMP is
still not integrated — see below.

**Registry UI pass** (25 Nov 2026), after a logged-in audit of every screen in
the flow. On the platform's own screens, through metadata only: the household
list no longer repeats the ID in four columns; check results read *Yes/No*, not
*True/False*; the partner record shows its `PRT-` reference; the household form
is **ID, location, members** and nothing else — the Programme section is
**read-only on the record** and set only on the Assign households screen. On
our screens: the CSV column matcher recognises the headers partners actually use
(it found 1 of 6 in a typical file, now 6 of 6), the batch page speaks in words
and fills the button for the next step, long messages wrap instead of running
off the page, the mapper folds once applied, and the assignment screen keeps the
Assign button in view. The empty *Import from verifiable credentials* menu group
is gone from both menus.

**Paused, not deleted** (25 Nov 2026, client): **the MoU**, **the ID expiry
date** and **the ID renewal flow**. All their code stays; each is switched off in
one place. The demo guide's *Paused, not deleted* table says where and how to
bring each back. **Trap:** the MoU is switched off by `MOU_REQUIRED` in **two**
places — the registry (`domain_services.py`) and PBMS (`rpcms_db.py`). If they
disagree, PBMS links a partner the registry then refuses for every household.

**Navigation** (25 Nov 2026, approved): the header now carries *Households,
Partners, Import, Assign, Approvals ▾* on every page (*Assign* is a plain link since 8 Dec 2026) — the platform had none,
and Import and Assign were reachable only from a register's ⋯ menu. This makes
**three** replaced upstream files (`Header.tsx`, plus the two menu files; a fourth, the export-list route, came on 9 Dec 2026); the
links themselves are a new file, `RpcmsNav.tsx`.

Still not done from the audit, because each needs another upstream file replaced
(not approved): the grey photo box on household cards; card view as the default;
blank labels ("Programme:") for unassigned households in card view; and
US-format dates on date inputs.

**Three fixes from the client's review** (22 Dec 2026, on `develop`):
*Who receives it* gains **How it is given** for a group of members, either
*to each of them* or *once per household*. PBMS's cap, which had split
*150,000 to each child* across the children, is removed (migration
`17.0.1.0.7`). **Benefit types** are a list admins edit at PBMS › Master Data ›
Benefit types, saved to Master Data's `ASSISTANCE_TYPE`. A **rejected partner
registration** has a *Correct and resubmit* button that opens a new draft with
the partner's details copied over; this is the **fifth** replaced upstream UI file,
`IntakeFormSubmissionView.tsx`. See WORKLOG 22 Dec 2026.

### Not built / open questions

* **Household members hold per-person data** (name, sex, age, relationship),
  added at the client's request. It reverses decision **D18**. It is captured by
  the partner and never copied from ProGres, but holding it is a consent
  question for OPM and UNHCR. **Fictional data only until that is settled.**
* **The assistance ledger is retired (17 Dec 2026).** *Delivered* is summed
  from PBMS's own distribution lines marked *Distributed*. **Mark distributed**
  refuses a second handover to one person in one cycle, and a person who moved
  household after the first household started distributing gets no second share
  (the entitlement list says so under *Receives elsewhere*).
* The partner dropdown on the household form is not filtered by programme (the
  platform's code-list widget cannot cascade from another list); the server
  refuses a partner that is not linked.
* One flat entitlement amount per household per cycle. PBMS supports
  multipliers; not exposed.
* **The entitlement limit is unsettled policy.** `max_quantity` on the programme
  benefit code currently holds the amount per household, at the client's
  instruction ("as of now"), and going over the programme amount warns rather
  than blocks. Both are waiting on OPM's answer.
* MoU signing is a demo checkbox. **UGPass is not called**, though the mock
  exists and does real ECDSA signing.
* **AMP is PBMS's own record, not the real AMP.** The section above is where
  OPM enters commitments by hand. Whether the real integration **pulls**
  commitments from AMP (making these read-only copies) or **pushes** expenditure
  back to it is the open question the signed-off mock raises and nobody has
  answered. The screens are the same either way. The AMP and NIMES connectors in
  the registry exist but are still called from nowhere.
* **"Delivered" is 0 until the distribution desk marks a share distributed**
  (step 10). The record says so in words rather than showing a bare zero.
* Compliance vocabulary was never reconciled with the client's wording
  (`NOT_CHECKED / PENDING / COMPLIANT / NON_COMPLIANT / EXPIRED` vs their
  Draft / Pending verification / Compliant / Suspended).

---

## 6. Which documents to trust

| Document | Status |
|---|---|
| **`refugee-registry/docs/DEMO_GUIDE.md`** | **Current and authoritative.** Running, ports, databases, every step, demo script, limitations |
| `refugee-registry/README.md` | Current, shorter |
| `docs/WORKLOG.md` | Chronological. The last four entries (17–18 Nov) describe the architecture as it now is. Earlier entries describe retired designs |
| `docs/DECISIONS.md` | Mostly valid, but **D18 (no HouseholdMember register) is reversed** and anything about the console or mock PBMS is superseded |
| **`docs/kt/`** | **Current.** The knowledge-transfer set: modules, containers, databases, execution traces, integration, debugging (23 Nov) |
| `docs/PINS.md` | Current. Every pinned version and reference-clone SHA |
| `docs/RUNNING.md` | **Deleted** in the 19 Nov cleanup. It described `dev/up.sh`, the retired `:18200` console and the old reference stack. Other docs still link to it; they are wrong, not incomplete |
| `docs/rpcms-workflow.md` + `docs/*.docx` | The client's requirement document (the `.docx`, supplied by the user, is the source of record; the `.md` is a greppable extraction) |
| `docs/gen1-reuse-notes.md` | The Gen 1 ideas adopted; cited by the ledger and referral models |
| Removed 23 Nov | `gen1-inventory.md`, `gen1-keep-remove.md` (the finished Gen 1 removal audit), the 17 Nov progress deck `.pptx` and its generator `.deck-source.js`. All four are in `~/rpcms-docs-backup-2026-11-23.tar.gz` (sha256 alongside) |

---

## 7. Gotchas that cost real time

These are not obvious and each one cost hours.

**eSignet / biometrics** (details in `docs/kt/13-biometric-distribution-esignet.md`)
* eSignet loops on restart (after a reboot) with only `replace client/...?` in
  its log: its start script cannot run twice in one container. `./run.sh
  esignet` recreates it when it is not already up (11 Dec 2026).

* The MOCK scanner must run under `uvicorn --http h11`, and its CORS must name
  the SBI verbs: otherwise eSignet's page finds no device, with no clear error.
* eSignet's CSRF header takes the masked token from the body of
  `/v1/esignet/csrf/token`, not the cookie. eSignet signs with PS256.
* `refugee-esignet_esignet_pgdata` and `refugee-esignet_esignet_keystore` go
  together: the keystore unlocks the keys stored in the database.

**Registry / platform**

* **The staff API caches form metadata in process.** After changing register
  metadata you must restart it or the UI serves the old form. `./run.sh seed`
  does this for you.
* **`"section-editable"` must be ABSENT from a section's UI schema.** `true`
  makes the UI ignore every field's `widget-readonly`; `false` makes the server
  refuse every change request ("section is not editable"). Absent is the only
  value that gives read-only fields *and* editable records.
* **`tab_label` must match `^[a-z][a-z0-9_]*$`** — it is a translation key. A
  human label makes the record view's Edit fail with `SYS-ERR-001`.
* **Every register needs a `G2PRegisterDomainService<Mnemonic>`** in
  `register_domain/services/`, resolved **by name**. Without one, approving any
  change request on that register fails. A missing class is not a startup error
  — it surfaces much later as `SYS-ERR-001`.
* **Import an extension submodule only through the platform's alias.**
  `main.py` aliases the chosen extension into `sys.modules` as
  `openg2p_registry_extensions` before anything imports it, and the platform
  then imports submodules under that name. Import `openg2p_registry_refugee_
  extension.anything` as well, in the same process, and the submodule is loaded
  TWICE under two names - so every SQLAlchemy model is declared twice and the
  next query dies with *"Table 'g2p_register_assistance_ledger' is already
  defined for this MetaData instance"*. **A script is not exempt.** A script
  that only touches its own tables can use either name, because it uses one;
  but the moment it reaches the platform's intake service it needs the alias to
  exist at all (`No module named 'openg2p_registry_extensions'`) *and* needs to
  have used nothing else - `scripts/bulk_import.py` does the aliasing on its
  first line, before any other import, exactly as `main.py` does, and imports
  the extension only as `openg2p_registry_extensions`. Both failure modes
  surfaced as every household failing to submit, for a reason that mentioned
  neither imports nor names.
* **A controller mounts nothing until `post_init()` is called.**
  `BaseController.__init__` only builds the `APIRouter`; `post_init()` is what
  runs `app_registry.get().include_router(...)`, and the platform calls it by
  hand on each controller. Construct one without it and the endpoints exist as
  methods, appear in no OpenAPI document, and answer 404.
* **The staff UI is built from source in this stack, not pulled.** The running
  container is `func-gate-rp-staff-ui`, built by the platform's own functional
  gate from `dev/ref-stack/registry-platform/ui/staff-ui`. So UI work IS
  possible here - an earlier session wrongly recorded it as an unbuildable
  upstream image. `./run.sh ui` copies that tree into `refugee-registry/.ui-build`,
  lays `refugee-registry/ui/` over it and builds
  `refugee-registry-staff-ui:local`, which takes port 3000 from the platform's
  own UI (that one is stopped). `package.json` is untouched by the overlay, so
  Docker reuses the cached `npm ci` and only the Next build runs - about a
  minute. The platform checkout is never written to.
* **`./run.sh` used to silently take the RPCMS import screens away.** `start()`
  begins its build step with `docker compose down --remove-orphans`, which
  removes our staff-ui (it is in the `ui` profile, and the `up -d` after it does
  not include that profile). The guard that followed tested for a *running*
  `refugee-registry-staff-ui` - impossible at that line - so the `else` branch
  restarted the platform's stock UI, which has no import entries, with no error
  anywhere. **Fixed 24 Nov 2026:** the choice is made on the IMAGE
  (`docker image inspect refugee-registry-staff-ui:local`), and `./run.sh
  status` now prints which UI holds :3000 and whether the import screens are
  therefore present. If those screens ever vanish again, read that line first.
* **An Odoo ASSET change needs the owning module upgraded AND the bundle
  regenerated.** `run.sh pbms_addon` now upgrades `pbms_theme_extension` too
  (it was the one module in the image nobody upgraded), but even after an
  upgrade Odoo can keep serving the previously compiled
  `web.assets_web.min.css`. Clear it the way Settings › Technical ›
  *Regenerate Assets Bundles* does — unlink every `ir.attachment` whose `url`
  is `/web/assets/%` — and reload. Check what is really served by reading the
  `<link href>` on `/web` and fetching that exact URL; the hash changes when
  the sources change.
* **PBMS toasts were sticky and their close button was invisible.** Two
  separate bugs that looked like one: `_notify` in `g2p_refugee_programme`
  passed `sticky: kind != "success"`, so every info/warning panel stayed for
  the session and they stacked up; and the theme forced
  `.o_notification_close { color: #ffffff }` while Odoo 17 draws a notification
  as a **white body with a coloured left border** (the theme's `bg-*` rules are
  from an older Odoo and match nothing), so the X was white on white. Both
  fixed 24 Nov 2026.
* **"Import from file" is drawn TWICE, by two different components.**
  `useRegisterIntakeMenuItems.ts` draws the register's ⋯ menu at
  `/register/<register>`; `components/ui/AddNewDropdown.tsx` draws the
  **Create new submission** button at `/intake-form/<register>`. Patching one
  and not the other leaves the feature missing from whichever screen the user
  is actually on - which is exactly what happened on the first attempt. These
  two files are the whole UI patch; keep it to two.
* **RPCMS has no `g2p_registry_import_file_configurations` row, and wants
  none.** That table is what fills "Import from file", and every row in it
  opens the platform's `ImportModal`, which hands the file to
  `import_file_process_worker`. With the table empty the button says "No
  options available", so the RPCMS entries are injected into that group in the
  UI instead. Seeding a row would wire the button to the wrong pipeline.
* **Do not add an icon key to `RegisterIntakeMenuIconKey`.**
  `RegisterIntakeMenu.tsx` holds a `Record` over that union, so a new key makes
  TypeScript fail the build and drags a third file into the patch. The RPCMS
  entries sit inside the existing `importFile` group and reuse its glyph.
* **The UI's `proxyToBackend` cannot carry these screens.** It forces POST,
  wraps the body in the G2PRequest envelope and reads the reply as JSON, so a
  GET of a table, a multipart upload and a `text/csv` download each break on
  one of those. `src/app/api/rpcms-import/[...path]/route.ts` forwards the
  method, body and status unchanged and adds the session from the httpOnly
  cookies via `requireAuth`.
* **"Is this a refugee programme" has TWO definitions in PBMS.**
  `is_refugee_programme` and `target_registry = 'refugee_household'`. The
  submission's own `check_programme` selects on the second; anything that
  offers a programme for selection must therefore require BOTH, or the screen
  cheerfully offers a programme the submission then refuses.
* **If a half-built draft's cleanup fails too, the draft stays.** The
  `delete_submission` in the import's failure path is broken by exactly the
  things that broke the save - an import error, a dead pool - so an
  environmental failure leaves a DRAFT submission with no content. The import
  now names the orphan's id in the error it records, as well as logging
  `ORPHANED DRAFT`. Find them with
  `select s.submission_id from g2p_intake_form_submissions s left join
  g2p_intake_form_refugee_households f on f.submission_id = s.submission_id
  where s.draft_status = 'DRAFT' and f.submission_id is null`, and delete them
  through `delete_submission`, not with SQL.
* **Finalizing a submission needs the CALLER's bearer token.**
  `finalize_submission(..., bearer_token=, requester_sub=)` starts the
  submission's AWE approval request, and
  `G2PAweIntegrationService.start_intake_submission_workflow` calls
  `_require_bearer` with **no service-token fallback** - unlike
  `start_change_request_workflow`, which has `skip_awe_when_token_missing`.
  Omit it and every submission fails with `AWE_BEARER_TOKEN_REQUIRED`
  (`AWE-ERR-008`). Any code path that finalizes must take the token from the
  request with `bearer_from_request(request)`, exactly as
  `g2p_intake_form_data_controller` does - the bulk import did not, and that
  is what the client hit. Using the staff user's own token is also what makes
  the approval auditable: AWE records who asked.
* **A process with AWE unconfigured finalizes submissions that nobody can
  approve.** `start_intake_submission_workflow` returns early when
  `awe_enabled` is false, so the submission becomes FINAL/PENDING with
  `awe_request_id` NULL and **no approval task exists**. It looks submitted.
  Script containers are the trap: `./run.sh import`'s container has no
  `REGISTRY_STAFF_PORTAL_API_AWE_*` variables, so the CLI's `submit` used to
  create exactly these. It now prints a warning first
  (`approval_workflow_note`). Find the bad ones with
  `select submission_id from g2p_intake_form_submissions where draft_status =
  'FINAL' and awe_request_id is null` and delete them through
  `delete_submission`. **A real approval needs a real staff session**, so
  submit from the staff UI.
* **`MasterDataClient.get_staff_access_token()` returns None here.** It needs
  client-credentials settings (`master_data_*` auth) that this stack does not
  set, so the service-token fallback that the change-request path relies on is
  unavailable. Do not design an unattended path around it without checking.
* **The database pool is TWO connections wide**
  (`REGISTRY_STAFF_PORTAL_API_DB_POOL_SIZE=2`, overflow 2). Never hold a
  session open across an external call or a loop that opens its own sessions:
  the bulk import's submit loop did, each submission needs several sessions of
  its own, and the cleanup that deletes a half-built draft then failed waiting
  for a connection the loop itself was holding - leaving orphaned drafts in the
  approval queue. Read what you need, close the session, then do the work.
* **A primary key's `default=` is applied at FLUSH, not at construction.** So
  `parent = Model(); child = Child(parent_id=parent.pk)` writes a null
  `parent_id`. Generate the id in Python (`str(uuid.uuid4())`) and pass it
  explicitly when you write parent and children in one go.
* **`widget-data-helptext` is never drawn.** The platform's schema defines it
  and `schemaTranslation.ts` translates it, but no widget in `ui-widgets`
  renders it. The only text an intake form shows next to a field is its
  `widget-label` and, on text inputs, its placeholder — a `TableWidget` does
  not even draw its own label, only its column labels. So the form has nowhere
  to explain itself: if a field needs a sentence, the sentence has to be in the
  label, or the field does not belong on the form.
* **A field the system fills in does not belong on the intake form.** It can
  only render as a label above an empty box, which reads as broken — Household
  Composition did, for exactly this reason. Tag the section `VIEW_ONLY` in
  `scripts/generate_register_metadata.py`: it then appears on the saved record,
  where the value exists, and is left out of — and explicitly `DELETE`d from —
  `g2p_intake_form_ui_tab_sections`. Leaving it out is not enough: the seed is
  an upsert, so a row an earlier version wrote survives on every database that
  ran it.
* **Untranslated keys render raw.** The UI does `t.has(key) ? t(key) : key`.
  Labels live in `registry_languages.domain_translation`, generated by
  `scripts/generate_register_metadata.py` (`TRANSLATIONS` + location codes).
  **Add a field, add its label**, or it shows as `some_column_name`.
* **Section layout = one vertical panel per column.** Each panel gets an equal
  width share, and a widget is laid out label | input. One panel puts inputs at
  ~50%; the geo widget builds its own 2-column grid at 25%/75%. Mixing them
  misaligns the form. Rule: two equal columns, or one column holding a
  full-width widget (geo picker, members table). A test enforces it.
* **`run.sh` must never call the platform's `run-compose-gate.sh` on an existing
  stack** — that script starts with `docker compose down -v` and would destroy
  the registry database, Keycloak and Master Data. `platform_up` now starts a
  stopped stack instead; keep it that way.
* **celery-beat is what enqueues ingest.** Without it an approved submission
  sits at `register_ingest_process_status = PENDING` for ever.

**PBMS**

* **An addon edit does NOT reach Odoo by itself.** The RPCMS addon is baked into
  `refugee-pbms-odoo:local`, not mounted. `run.sh` builds the image, but
  `docker compose start` reuses the existing *container*, which still runs the
  old build — so the code is compiled and silently not loaded. `pbms_up` now
  compares each container's image id with the freshly built one and recreates
  when they differ. If you ever edit the addon and nothing changes, check that
  first: `docker inspect -f '{{.Image}}' refugee-pbms-odoo` against
  `docker image inspect -f '{{.Id}}' refugee-pbms-odoo:local`.
* **`run.sh` upgrades THREE PBMS addons, not one.** It used to upgrade only
  `g2p_refugee_programme`, so an edit to `g2p_registry_type_addon` (the Base
  Registry list) or to `g2p_registry_addon` (its models, views and menus) was
  built into the image and never applied to the database - the old menus and
  dropdown entries simply stayed. `pbms_addon` now upgrades
  `g2p_registry_type_addon`, `g2p_registry_addon`, `g2p_refugee_programme`, in
  that order.
* **One field shown twice in an Odoo form shares its modifiers.** The web client
  keeps one entry per field name per view, so a `readonly="1"` on one node makes
  **every** copy readonly. That froze the editable amount-per-household in the
  Cycles tab while the arch looked correct. Show a read-only *mirror* field
  (`rpcms_benefit_amount_shown`) instead of the same field twice.
* **An editable Odoo field only draws a box when it is `required`.** A non-required
  input renders borderless and reads as static text. Before concluding a field is
  readonly, check the DOM for an `<input>` — the screenshot will not tell you.
* **PBMS's rule tabs used to drift from our own fields.** Until 18 Dec 2026 the
  addon kept its own amount and rule builder and wrote them into PBMS's rules,
  so a rule edited in PBMS's tab disagreed with the screen and PBMS computed
  the stale figure. Since then PBMS's tabs are the **only** place: the amount
  and who receives it are read from the entitlement rule, and nothing rewrites
  a rule once created. Do not reintroduce a second copy of either.
* **Upstream bug, fixed only in our fork:** `pbms-connectors`'
  `_combine_db` failed for any programme with 3+ eligibility rules
  (`'CompoundSelect' object has no attribute 'intersect'`). Fixed in
  `rpcms-pbms/.../computations/_transport.py` with a test. `refs/pbms-connectors`
  still has it. **Worth reporting to OpenG2P.**
* **A PBMS enrolment cycle locks once its list is approved**, so a new check
  after an approval needs a new enrolment cycle. That is PBMS's rule, not ours.
* Entitlement amounts are read **read-only from `pbms_bgtask`**; 4.0.0-rc.22 has
  no API that returns them.
* Odoo refuses to run as the `postgres` superuser — hence `pbms_user`.

**Docker — read this before cleaning anything up**

* **`rpcms-pbms_pbms_pgdata` and `rpcms-pbms_pbms_odoo_data` are the LIVE PBMS
  volumes**, in spite of the `rpcms-` prefix that everything else retired shares.
  `docker-compose.pbms.yaml` names them explicitly so the data survives a
  rebuild. Deleting them loses every programme, rule, cycle and entitlement.
* **The registry database lives in an ANONYMOUS volume** (a 64-hex name) created
  by the platform's own compose file, attached to `func-gate-rp-postgres-1`.
  Docker treats an anonymous volume as disposable the moment no container holds
  it. **Never run `docker volume prune`** — and never `docker rm` the platform
  containers as a way of restarting them. `./run.sh stop` / `./run.sh` is safe;
  it stops and starts containers and never removes them.
* The same container **bind-mounts** `dev/ref-stack/registry-platform/
  functional-testing/docker/compose-init-db.sh`. Moving or deleting that
  checkout breaks the stack on next start — another reason §2 keeps it.
* Pruning by name is what makes this dangerous: `docker ... prune` and
  `docker rmi $(docker images -q 'rpcms-*')` will take the two PBMS volumes'
  images and leave you with a stack that starts empty.

**AWE (approval workflow)**

* **Tasks on :3000 is the AWE queue, not a registry view.** Delete a submission
  straight from the database and its approval request stays, leaving a task
  pointing at nothing. `./run.sh reset-demo --orphans` clears exactly those.
* **The AWE foreign keys form a cycle** (`approval_task.decision_id` ↔
  `approval_decision.task_id`). No delete order works; clear the nullable side
  first. Its keys are `character varying`, not `uuid`.

---

## 8. How the user works

* **Reports and summaries go in the chat as markdown. Never publish artifacts.**
* **Stop any services you start.** The user drives the environment — if the
  stack was already running when you arrived, leave it running.
* They run commands themselves between sessions, so **check the live state
  rather than assuming** your last known state still holds.
* They test hard and report real bugs. When they do, reproduce it before
  theorising.
* Destructive actions need their say-so. The safety classifier will block bulk
  deletes; do not work around it — build the tool, show a dry run, let them run
  it. (That is exactly how `reset-demo` came about — and its first real run
  found three bugs in the path I could not test.)
* They are preparing demos for management, so **polish and clear error messages
  matter as much as correctness**.

---

## 9. If you change something, check these

```bash
./run.sh test                    # 168 tests; they encode most of §7
./run.sh reset-demo              # dry run: shows what a reset would remove
```

The suite deliberately guards the traps above: form metadata shape, the
platform's by-name contracts, the reset delete order against the real foreign
keys, browser/server validator agreement, and that every register table is
covered by a reset. If you add a register, a field or a form section, expect to
touch `scripts/generate_register_metadata.py` (layout, validators,
translations) and add a domain service.
