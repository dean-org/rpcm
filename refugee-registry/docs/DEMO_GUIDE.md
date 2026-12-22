# RPCMS demo guide

How to run the RPCMS refugee-programme demo, what each piece is, and a
click-by-click script for presenting it.

**All people and organisations in the demo are fictional.** Place names are
real Ugandan settlements.

---

## 1. What is running

There is no separate RPCMS application. Each step happens in the OpenG2P
system that owns it, on that system's own screens:

```
   OpenG2P REGISTRY  (staff UI :3000)                 OpenG2P PBMS  (Odoo :18069)
   ─────────────────────────────────                  ───────────────────────────
   2 Register NGO partner   intake form               0 Record AMP commitment
   3 Validate NGO           approve the submission    1 Create programme (draws on it)
   (4 Sign MoU — paused)                              5 Link partner          (gate)
   6 Register households    intake form + members     7 Enrolment cycle → list → Approvals
                                                      8 Disbursement cycle (with an end)
                                                      9 Its list → Approvals → Distribution
            │  refugee_registry DB                          │  pbms / pbms_bgtask DBs
            │                                                │
            │◄──── PBMS reads households (refugee_household adapter, celery) ──┤
            ├──── registry reads programmes, partner links, target areas ─────►│
            │                                                │
            └──────────►  Master Data  ◄─────────────────────┘
                 locations, code lists   PBMS publishes: active programmes,
                                         partners linked to them

   Mocks: ProGres v4 :18101 · URSB :18102 · NGO Bureau :18103 · UGPass :18104
```

| Piece | Where in the repo | What it does |
|---|---|---|
| Refugee registry extension | `refugee-extension/` | Registers, intake checks, and the **register domain services** that enforce steps 3, 4 and 6 |
| **PBMS addon `g2p_refugee_programme`** | `../rpcms-pbms/odoo/g2p_refugee_programme/` | Steps 1, 5, 7, 8, 9 inside the PBMS back office |
| Real PBMS | `docker-compose.pbms.yaml`, images from `../rpcms-pbms` | OpenG2P PBMS 4.0.0-rc.22 with the `refugee_household` register |
| Mocks | `mocks/` | ProGres v4, URSB, NGO Bureau, UGPass |
| Master Data seed | `seed/master_data.sql` | Locations and code lists |
| Demo seed | `scripts/demo_seed.py` | Demo partners, programmes, households (idempotent) |

What was retired: the mock PBMS (`:18105`) and the RPCMS console (`:18200`). The
console's data (programme dates, targets, rules, cycle states) was moved into PBMS
before it was removed.

---

## 2. Running the stack

```bash
cd refugee-registry
./run.sh              # everything, in order (first run: several minutes)
./run.sh demo-seed    # load the demo dataset (safe to re-run)
```

`./run.sh` does, in order:

1. starts the OpenG2P platform stack if it is not running;
2. creates the `refugee_registry` database;
3. seeds Master Data (locations and code lists);
4. stops the platform's own registry services (ours take their network aliases);
5. builds the registry images and the mocks;
6. starts the real PBMS, then **installs or upgrades the addon `g2p_refugee_programme`**,
   pulls the locations into PBMS and publishes the programme lists;
7. starts the registry and the mocks;
8. seeds the register metadata (forms) and approval policies, grants `admin/admin`,
   and restarts the staff API (it caches forms).

| Command | Does |
|---|---|
| `./run.sh status` | what is running, and the URLs |
| `./run.sh stop` | stops everything, keeps all data |
| `./run.sh pbms` | starts PBMS and installs / upgrades the addon |
| `./run.sh seed` | re-applies the register metadata, then restarts the staff API |
| `./run.sh seed-master-data` | re-applies locations and code lists (idempotent) |
| `./run.sh demo-seed` | loads the demo dataset (idempotent, never overwrites a record) |
| `./run.sh test` | runs the registry test suite inside the registry image |
| `./run.sh ui` | builds and starts the staff UI **with the RPCMS import screens** (about a minute; takes port 3000 from the platform's own UI) |
| `./run.sh import ...` | the CSV household import from the command line — `template`, `fields`, `upload`, `columns`, `auth`, `submit`, `show`, `lines`, `discard` |
| `./run.sh assign ...` | enrolling registered households in programmes (a household may be in several, never the same benefit twice) — `overview`, `partners`, `locations`, `programmes`, `pool`, `to-programme`, `enrolled`, `withdraw`, `history` (the serving partners follow from the zone) |
| `./run.sh reset-demo` | shows what a reset would remove — changes nothing |
| `./run.sh reset-demo --yes` | removes the demo data so the demo can be run again from nothing, including the survey submissions in ODK Central (moved to Central's trash) |
| `./run.sh reset-demo --orphans` | lists approval tasks whose record is gone; `--orphans --yes` removes them |

### Resetting

`./run.sh reset-demo` with no argument is a dry run: it prints every table and
PBMS record that would go, and changes nothing. Add `--yes` to do it.

**Removed:** every partner, household, member, ledger entry, referral, survey and
renewal request, with their history and intake-form rows; every intake submission
and change request, with their documents and verifications; the approval requests
those raised; every **refugee** programme in PBMS with its rules, cycles,
beneficiary lists, results and entitlements; the partner agencies; and every AMP
record, with the reference counter put back to where a fresh system starts.
Programmes on other registers are left alone.

**Kept, so the system still works:** the registers and their forms, the approval
policies, Master Data (locations and code lists), the Keycloak logins, and PBMS's
copy of the locations.

Afterwards, either `./run.sh demo-seed` to load the demo data again, or start at
step 1 and build everything by hand.

To go further than that — a genuinely virgin platform, including new Keycloak
users and empty Master Data — stop everything, remove the platform stack
(`docker compose -p func-gate-rp -f <gate compose file> down -v`) and run
`./run.sh` again. That takes several minutes and is rarely what you want.

One-time, for browser login on :3000 (the platform issues `http://keycloak:8080` URLs):

```bash
grep -q '^127.0.0.1[[:space:]]\+keycloak$' /etc/hosts || echo '127.0.0.1 keycloak' | sudo tee -a /etc/hosts
```

### Environment variables

**Registry** (`docker-compose.yaml`, staff API)

| Variable | Default | Meaning |
|---|---|---|
| `REFUGEE_PBMS_DB_DSN` | `postgresql://pbms_user:pbmspass@refugee-pbms-postgres:5432/pbms` | read-only: programme status, partner links, target areas (household form) |
| `REFUGEE_PROGRES_BASE_URL` etc. | mock containers | the mocked external systems |

**PBMS Odoo** (`docker-compose.pbms.yaml`, used by the addon)

| Variable | Default | Meaning |
|---|---|---|
| `RPCMS_REGISTRY_DSN` | `postgresql://registry_user:functest123@postgres:5432/refugee_registry` | read: partner validation / MoU status, households |
| `RPCMS_MASTER_DATA_DSN` | `postgresql://master_data_user:functest123@postgres:5432/master_data` | read locations; write the RPCMS_PROGRAMME / RPCMS_PARTNER lists |
| `RPCMS_BGTASK_DSN` | `postgresql://pbms_user:pbmspass@pbms-postgres:5432/pbms_bgtask` | read: households on each PBMS list and their entitlements |

**PBMS adapter and workers**

| Variable | Default | Meaning |
|---|---|---|
| `PBMS_REFUGEE_REGISTRY_DSN` | the registry DB | where PBMS's adapter reads households |
| `BG_TASK_CELERY_BEAT_PRODUCER_FREQUENCY` | `5` | seconds between PBMS work scans |
| `BG_TASK_CELERY_WORKERS_G2P_BRIDGE_BASE_URL` | `http://bridge-disabled.invalid` | deliberately unreachable: no payments |

---

## 3. Ports

| Port | Service | Notes |
|---|---|---|
| **3000** | **Registry staff UI** | `admin` / `admin` — steps 2, 3, 4, 6 |
| **18069** | **PBMS (Odoo)** | `/web`, `admin` / `admin` — steps 1, 5, 7, 8, 9 under **Programs** |
| 18082 | Registry staff API | `/docs` |
| 18083 | Registry partner API | `/docs` |
| 18070 | PBMS staff API | `/docs` |
| 15432 | Postgres — registry, Master Data, AWE, Keycloak | |
| 15433 | Postgres — PBMS (`pbms`, `pbms_bgtask`) | |
| 18101 | MOCK ProGres v4 | `/docs`, `/__mock__/known-ids` |
| 18102 | MOCK URSB | |
| 18103 | MOCK NGO Bureau | |
| 18104 | MOCK UGPass | not called: the MoU is out of the flow |
| 8080 / 18080 | Keycloak | admin console `admin` / `admin` |
| 18110 | eSignet login page + API | only after `./run.sh esignet` — biometric authentication at distribution |
| 127.0.0.1:4501 | MOCK biometric scanner (MOSIP MockMDS) | only while `./run.sh scanner` runs, in a terminal of its own; no page: eSignet's login page talks to it |
| 18112 | MOCK UNHCR BIMS | `/__mock__/log` — why each match passed or failed |

No host port: AWE, Master Data API, MinIO, id-generator, Redis, the registry and PBMS celery workers.

---

## 4. Connecting to the databases

PostgreSQL 16.

| Database | Host:port | User / password | Holds |
|---|---|---|---|
| `refugee_registry` | localhost:15432 | `registry_user` / `functest123` | partners, households, members, ledger |
| `master_data` | localhost:15432 | `master_data_user` / `functest123` | locations, code lists, RPCMS programme / partner lists |
| `pbms` | localhost:15433 | `pbms_user` / `pbmspass` | PBMS: programmes, agencies, rules, cycles, lists, RPCMS results (`g2p_refugee_*`) |
| `pbms_bgtask` | localhost:15433 | `pbms_user` / `pbmspass` | PBMS worker output: `beneficiary_list_details` |

Superuser on :15432 is `postgres` / `functest123`; on :15433 `postgres` / `pbmspass`.

```bash
psql "postgresql://registry_user:functest123@localhost:15432/refugee_registry"
psql "postgresql://pbms_user:pbmspass@localhost:15433/pbms"
```

pgAdmin / DBeaver: host `localhost`, port `15432` or `15433`, database and user as above.

```sql
-- refugee_registry: partners through steps 2-4
select functional_record_id, organisation_name, compliance_status, validation_status,
       validated_by, mou_status, mou_signed_by from g2p_register_ngo_partners;
-- households and members
select h.progres_id, h.programmes, h.registered_by_partner, h.household_size, count(m.*)
  from g2p_register_refugee_households h
  left join g2p_register_household_members m on m.link_internal_record_id = h.internal_record_id
 group by 1,2,3,4;
-- programme enrolments (one row per household per programme; WITHDRAWN rows kept)
select h.progres_id, e.programme_code, e.status, e.enrolled_at, e.withdrawn_reason
  from g2p_rpcms_programme_enrolments e
  join g2p_register_refugee_households h on h.internal_record_id = e.internal_record_id
 order by 1, 2;
-- pbms: per-household results and entitlements
select p.program_mnemonic, r.household_ref, r.eligible, r.explanation
  from g2p_refugee_eligibility_result r join g2p_program_definition p on p.id = r.program_id;
select c.rpcms_name, e.household_ref, e.amount, e.state
  from g2p_refugee_entitlement e join g2p_disbursement_cycle c on c.id = e.cycle_id;
```

---

## 5. The end-to-end flow

**Getting around (since 25 Nov 2026).** The header on every page of :3000 carries
*Households · Partners · Import · Assign · Approvals ▾* — the registers, the CSV
import, the assignment screen and the approval queues, in the order the flow
uses them. The register ⋯ menus still lead to the same places.

Every step checks the one before it. A blocked step says why, on screen.

| # | Step | Screen | Enforced by | Written |
|---|---|---|---|---|
| 0 | Record the donor commitment | PBMS › **AMP** › **New** | addon (`amp_record.py`) | an AMP record: donor (typed) and commitment. The reference `AMP-UG-<year>-NNNNN` is generated on save. Nothing else is entered — what is assigned and what is delivered appear on the record by themselves |
| 1 | Create programme | PBMS › Programs › **Create Program**, Base Registry *Refugee Household* | addon (`program.py`) | programme + RPCMS fields. **Funding**: one committed AMP record, which sets the **programme amount** (the budget) and the donor — both read-only from then on; the **amount per household** is the *Amount* in PBMS's **Entitlement Rules** tab, with *Who receives it*. Automatically, once (never overwritten later): approval stage per cycle type, benefit code `<code>-BEN` (hidden: every amount is money), entitlement rule `<code>-ENT` (amount 0 until set), eligibility rule 1 *households assigned to this programme* (locked) and a default rule 2 *Household size at least 5* in PBMS's **Eligibility Rules** tab, each rule stated as household field / comparison / value with its SQL query shown. Programme published to Master Data |
| 2 | Register NGO partner | :3000 › NGO Partners › ⋮ More › Intake Forms › `ngo_partner_intake` | intake hook | URSB + NGO Bureau checks run as the section saves; compliance, evidence and location codes stored; partner reference `PRT-<last six URSB digits>` derived; validation `PENDING` |
| 3 | Validate NGO | :3000 › Tasks › Form Submissions › View details › **Approve** / **Reject** | domain service `post_ingest` | approved + checks passed → **VALIDATED** (reviewer, time); approved + checks failed → **REJECTED** with the reason; rejected → never enters the register |
| 4 | ~~Sign MoU~~ — **paused** | — | — | **Out of the flow since 25 Nov 2026**: RPCMS cannot hold a signed MoU. The section is on no form or record and the partner gate no longer asks for one. The code is kept, switched off by `MOU_REQUIRED = False` in the registry (`domain_services.py`) and in PBMS (`rpcms_db.py`) — see *Paused, not deleted* below |
| 5 | Link partner | PBMS › the programme › *Partners* tab › **Link partner** | addon (link gate on create) | `g2p.agency` + `g2p.agency.program.benefit.codes`; only VALIDATED + compliant + current permit, on any path. Partner list republished to Master Data |
| 6 | Register households | :3000 › Refugee Households › ⋮ More › Intake Forms › `refugee_household_intake` (or **Import from file**); then approve | intake hook + domain services | Two sections: **location**, then **members** — each person with their **own ProGres ID**, every one authenticated with ProGres v4, exactly one head. The household is issued its own ID, **HH-<year>-<number>**, and its ProGres ID is the head's (since 8 Dec 2026). The location must be the **full address, down to the zone** — the form will not save a coarser one. No programme — it is set afterwards on the **Assign households** screen, which checks the programme's target area; the partners serving the household then follow from its zone (since 8 Dec 2026). On approval: household + members; size and composition calculated from the members. The record shows the programme **read-only**; its partner field only records who registered it |
| 7 | Enrolment list | PBMS › **Enrolment Cycles** › **Create New Cycle** › **View** › Create New Version; then **Approvals** (PBMS's own screens, as on play.openg2p.org) | PBMS celery + addon collect | PBMS's worker evaluates the programme's Eligibility Rules against the registry; within a minute the programme's *Household results* tab shows each household with ✓/✗ per rule (UNIQUE per household); approval locks the list for cycles |
| 8 | Create cycle | PBMS › **Disbursement Cycles** › **Create New Cycle** (schedule date and **cycle end**); later **Close cycle** | addon (`disbursement_cycle.py`, cycle wizard) | PBMS disbursement cycle, *Awaiting approval*; cycles of one programme never overlap; must lie within the programme's dates; needs an approved enrolment list |
| 9 | Entitlements | the cycle › **View** › Create New Version; then **Approvals** | PBMS celery + addon collect | disbursement-stage list; PBMS computes entitlements from the Entitlement Rule; recorded per (cycle, household), eligible households only; **assigned and remaining** update on the programme; once approved the cycle is *Open for distribution*. **No payment**: the addon sets the list's envelope status to *not applicable*, so PBMS creates no envelope and never calls G2P Bridge |

### The currency is configured, not compiled in

RPCMS is built for Uganda, but nothing about it is Ugandan. Amounts show
**UGX** by default and the code is set in two places, which should agree:

| Where | Setting | Takes effect |
|---|---|---|
| PBMS | **PBMS › Master Data › RPCMS Settings** — type the code, **Save** | immediately, on every screen and message, with no restart |
| Registry | **`RPCMS_CURRENCY_CODE`** before `python3 scripts/generate_register_metadata.py`, then `./run.sh seed` | the form labels it regenerates |

The PBMS screen writes the system parameter `rpcms.currency_code`, so a
deployment that sets that parameter directly (Helm, a SQL seed) still works.
It has its own menu item because Odoo hides Settings › Technical behind
developer mode, which made the setting configurable and unreachable at the
same time. Changing it **relabels**; it converts nothing — a deployment has
one currency, and what is stored is already in it.

Field labels carry no currency ("Commitment", not "Commitment (UGX)"): an Odoo
label is fixed when the class is defined and cannot read a setting. The
currency appears in every sentence the system writes — *"UGX 150,000 of
UGX 1,200,000,000 assigned"* — and once per group of amounts, as the read-only
**Currency** field.

### Partners are called partners

The screens say **Partner**, not "NGO Partner" (25 Nov 2026): every partner
here is an NGO or agency, so the prefix added nothing. Only labels changed —
the register mnemonic `NGOPartner`, the tables and every `PRT-` reference are
identifiers and are unchanged.

### Linking and unlinking a partner

PBMS › the programme › **Link partner** lists every partner in the registry
with `Compliant`, `Not compliant` or `Already linked`, and where it operates.
Tick one or more and press **Link partners**. The list is rebuilt each time the
dialog opens, so a partner validated a moment ago is there without reloading
the page.

**Linking is what makes a partner serve.** A partner serves the households of
a programme it is linked to **in its own zone** — worked out, never stored
(since 8 Dec 2026). Link one and the households in its zone are served by it at
once. Only one partner may work in a zone (10 Dec 2026), so the dialog marks
a partner whose zone another registry partner also works in *Zone not its own*
and will not link it.

**Unlink** is on each row of the *Partners* tab, and it is **allowed**. Nothing
in the register points at the link, so nothing is left dangling. The message
says what it changes: how many of the programme's households in that zone are
still served by another partner, or — a warning — that they **now have no
partner, until one working there is linked**. Their programme is unchanged.

### Paused, not deleted (25 Nov 2026)

Three things are out of the flow at the client's request. **None of their code is
deleted**; each is switched off in one place and can be brought back.

| What | Off the screens | Where it is switched off | To bring it back |
|---|---|---|---|
| **The MoU** — RPCMS cannot hold a signed MoU | the MoU section on the partner form and record; the MoU columns in PBMS's Partners tab | `MOU_REQUIRED = False` in `register_domain/services/domain_services.py` **and** in PBMS `models/rpcms_db.py` (they must agree); the section is in `PAUSED_SECTIONS` in `scripts/generate_register_metadata.py`; `SIGN_MOU = False` in `demo_seed.py` | move the section back into `SECTIONS`, set both switches to `True`, `./run.sh seed`, `./run.sh pbms` |
| **The ID expiry date** | the household form, record, list, filters and the CSV import (the import reads its fields from the form, so the column simply stops existing there) | the widget is commented out in `generate_register_metadata.py`; the import's submit payload line beside it | uncomment both, `./run.sh seed` |
| **The ID renewal flow** | it never had a screen; it is out of the documented flow | marked PAUSED on the model (`id_renewal_request.py`) and its register definition — kept registered so the model, tables and domain service stay intact | restore the expiry date first |

The columns stay in the database, and an existing partner's MoU or household's expiry is
kept — nothing is shown or asked for.

### The two amounts, and the budget

A programme carries two different sums. Keeping them apart is the point: the old
single field sat on the programme page labelled *per household*, which everyone
read as the programme's own amount.

| | Where | What it means | Who uses it |
|---|---|---|---|
| **Programme amount** | Programme page, *Refugee programme (RPCMS)* | The budget for the whole programme — every household, every cycle | RPCMS only. PBMS has no field for it |
| **Amount per household** | PBMS's **Entitlement Rules** tab, *Amount* of the programme's one rule | What one eligible household (or each eligible person, when the rule has a multiplier) is entitled to in a cycle | PBMS applies it directly; the programme page shows it read-only |

**Who receives it, and how it is given** (22 Dec 2026). *Who receives it* is
the household, or a group of its members: children, adults, the elderly. For a
group the rule also asks **How it is given**:

* *To each of them*: UGX 150,000 for each child, so a household with three
  children is entitled to UGX 450,000, one line per child.
* *Once per household*: UGX 150,000 for a household with at least one child,
  however many it has; one line, collected by the head.

Before this, *to each child* gave a three-child household 150,000 split three
ways: PBMS caps every entitlement at its benefit code's maximum, and RPCMS had
set that cap to the amount itself. The cap is gone (`./run.sh pbms` removes it
from existing programmes). Once a programme has distributed aid, neither
choice can change.

**Benefit types are a list you edit** (22 Dec 2026): PBMS › *Master Data ›
Benefit types*. Add one, rename it, or drag to reorder; delete one no programme
uses. The code is made from the name and never changes once created, since
programmes and the registry's same-benefit check hold it. It is saved to Master
Data, which the programme's *Benefit type* dropdown already reads.

The *Budget* block on the programme page then tracks the two against each other:

* **Assigned so far** — every entitlement still `assigned`, across all cycles. An
  entitlement superseded by a later run no longer counts.
* **Remaining** — programme amount minus assigned.
* a line in plain words, e.g. *UGX 750,000 of UGX 5,000,000 assigned, UGX 4,250,000
  left — enough for 28 more households at UGX 150,000 each.*

Two guards, deliberately different in strength:

* **Blocked:** an amount per household larger than the whole programme amount.
* **Shown, not blocked:** entitlements that take the programme over its amount.
  They are recorded, and the programme's *Budget* block says it is over. Whether
  OPM allows a programme to be over-committed is a policy question that is still
  open, and RPCMS makes no payment either way.

Changing the amount and making a new version of the cycle's list replaces the
amounts in that cycle; it never duplicates them.

### The AMP record: where the money comes from, and where it went

A programme's money comes from **an AMP record** — a donor commitment — and the
programme takes a **share** of it: the *Amount allocated to this programme*,
typed on the programme's Funding group, with what is still available on the
record shown beside it as you type. One record can fund several programmes
(since 8 Dec 2026). The AMP screen is PBMS › **AMP**, next to Programs.

* **The list** shows four columns: reference, donor, commitment, status. Nothing
  about spending. That is a question about one record, so it is answered on the
  record.
* **The record** shows the commitment, how much of it is *allocated to
  programmes* and how much is *still available*, then what was *assigned to
  households* and *recorded as delivered*, with the programmes drawing on it
  and their shares underneath, and one line in plain words tying them together.
* **New** asks two things: a donor name and an amount. The donor is typed, not
  picked from a list — OPM has no donor list and a new donor can appear at any
  time. That name is what the programme then shows as its donor.

Three rules the screens enforce:

* **Programmes sharing a record can never take more than it commits.** Type a
  share bigger than what is left and the form turns red; saving it is refused,
  naming the other programmes. A record with nothing left is not offered in the
  dropdown, and a commitment cannot be lowered below what is allocated.
* **Only a *committed* record can fund a programme**, and a record in use cannot
  be deleted, closed or put back to draft.
* **A programme's budget is its share.** Cycles are checked against the amount
  allocated to the programme, not against the whole commitment.

**Assigned, delivered, paid — three different things.** *Assigned* is what PBMS
decided households are entitled to. *Delivered* is what partners **recorded** in
the registry's shared assistance ledger as handed over, attributed to the
programme through the household. Neither is a payment: RPCMS records assistance
and never pays. Nothing in the demo seed writes ledger rows, so **delivered is 0
on a freshly seeded system** — the record says so in words rather than leaving a
bare zero.

### Who decides what

* **PBMS decides eligibility and computes entitlements.** The addon explains each
  household's result with the same rules; a "mismatch" flag would show if they
  ever disagreed (0 in every test).
* **Every refugee programme's rule 1 is its scope**, `[('enrolled_in', '=', <code>)]` — the
  households ACTIVE-enrolled in it (a household may be in several programmes);
  enabled rules follow as INTERSECT. A disabled rule is not sent to PBMS.
* **Re-running never duplicates.** Results are UNIQUE per (programme, household),
  entitlements per (cycle, household). Results always come from the latest run; a
  household no longer listed is marked *superseded*, not deleted.
* **The registry owns partners and households; PBMS owns programmes and links.** Each
  reads the other directly, read-only. The only cross-system write is PBMS publishing
  its programme and linked-partner lists to Master Data, which the household form uses.

### Location master data

Region › District › Settlement › Zone/Block (`seed/master_data.sql`). Screens show names;
records store codes such as `UG-WN-YUM-BDB-Z3`. The registry forms use the platform's
cascading `geo-hierarchy` widget; PBMS keeps a synced copy (**Master Data › RPCMS
Locations**, *Sync from Master Data*) for choosing target locations.

### What the forms look like, and why

* **Every label is English.** The staff UI renders a label as
  `t.has(key) ? t(key) : key`, so an untranslated key shows raw - a column
  headed `functional_record_id`, a tab called `partner_details`, a status of
  `NON_COMPLIANT`. The platform ships English for its own terms and knows
  nothing about ours, and the registry had no language row at all. There is now
  one, generated with the forms (`g2p_registry_languages.sql`, 137 keys).
  **Add a field to a register and add its label to `TRANSLATIONS` in
  `scripts/generate_register_metadata.py`, or it will appear raw.**
* **Sections line up in two columns.** The section grid gives every vertical
  panel an equal share of the width, and a widget inside a panel is laid out as
  label | input. A section with ONE panel therefore puts its inputs at about
  half the width, while the geo widget - which builds its own two-column grid -
  puts its own at a quarter and three quarters. That is why Programme and
  Partner sat far to the right of Region and Settlement. Each section is now
  either two equal columns, or one column holding a widget that needs the full
  width (the location picker, the members table). A test enforces it.
* **Programme, Location and Members are separate sections**, so each is one
  clean screen with its own Next.
* **Validation as you type, and again on the server.** Names take letters,
  spaces, hyphens and apostrophes - no digits; a ProGres ID must look like
  `UGA-00600001`; a URSB number is 14 digits; a permit looks like
  `NGO/PMT/2024/2210`; an email must be an email; an age is 0 to 120. Each
  message says what IS allowed, because "Invalid format" helps nobody. The
  browser check and the server check use the same patterns, and a test fails if
  they drift apart.
* **The same person entered twice is refused.** Two members of one household may
  share a name - a child named after a parent - so a name alone is not a
  duplicate. The same name AND age AND sex is a row entered twice, and the
  message names both rows. Exactly one member must be the head.
* **An identifier already in use says so.** A ProGres ID or URSB number that is
  already registered, or already on another submission, is refused by name
  ("already registered as UGA-00423318", "already on an unfinished form"). A
  person's ProGres ID is checked against every member of every household. It
  used to surface as `SYS-ERR-001 - UNEXPECTED_ERROR` several clicks later.
* **A location outside the programme's area names the area it must be in.**
* **In PBMS, "Program Mnemonic" is labelled Programme code** with an example,
  and the description is labelled Programme name - people were typing the name
  into the code field.

### NGO intake form fixes

* **Root cause** of "Registration & Permit fields are editable": sections declared
  `"section-editable": true`, which makes the platform UI ignore every field's
  `widget-readonly`. Setting it to `false` instead makes the server refuse every edit
  ("section is not editable"). The key is now **left out**: read-only fields stay
  read-only and editable ones can be changed.
* **MoU:** paused (25 Nov 2026) — the section is on no form or record. When it was live,
  the status was read-only and set only by signing, and reference, dates and budget locked
  once SIGNED; that code is kept.
* **Server side:** values posted for server-owned fields (compliance, evidence,
  validation, MoU status / signer, location codes) are dropped, at intake and on every
  change request, and the real checks are re-run.
* **Household form:** cascading location, then members, each with their own ProGres
  ID — nothing else. The household's ID, its head's ID and ProGres result are
  read-only on the saved record; composition calculated from the members list. The ID expiry date and the
  programme/partner pair are not on the form (see *Paused, not deleted* and step 6).
* **Household Composition is on the record, not the form.** The counts are made
  from the members list when the household is ingested, so on the intake form
  the section could only ever be four labels above four empty boxes. It now
  appears on the saved household instead, filled in. Nobody types a household
  size in RPCMS.
* **A rejected partner can be corrected and resubmitted** (22 Dec 2026). A
  partner registration rejected for a wrong URSB or NGO Bureau number stays in
  the submissions list as *Rejected*. The approval step can only approve or
  reject, never send back. Open it and press **Correct and resubmit**: a new
  draft opens with everything the partner typed copied over (not the check
  results, which run again). Fix the number and submit it as usual. The
  rejected submission is not changed. Pressing the button again while that
  correction is still a draft or waiting for approval opens the same draft;
  once a correction is approved, the button says so instead.
* **Edits on :3000 now work at all.** Approving any change request requires a domain
  service per register; none existed, so every edit failed on approval. All seven
  registers have one now.
* **Tab labels** are translation keys (`partner_details`, `household_details`); the
  platform rejects anything else.

---

## 6. Demo script (about 15 minutes)

**Before the audience arrives**

```bash
./run.sh            # if not already running
./run.sh demo-seed  # safe to repeat
```

Open two tabs, both `admin` / `admin`: **http://localhost:18069/web** (PBMS) and
**http://localhost:3000** (registry).

What the seed gives you:

| | State |
|---|---|
| West Nile Relief Partners `PRT-412900` | validated, linked to both programmes |
| Nile Hope Uganda `PRT-318742` | registered, checks passed, **pending** |
| Yumbe Livelihoods Trust `PRT-988001` | registered, **not compliant** (dissolved, permit expired) |
| PRG-2026-001 Bidibidi Cash for Food 2026 | programme amount UGX 5,000,000; UGX 150,000 per household. Complete: 8 households, 5 eligible, cycle 2026-11 active, 5 × UGX 150,000 assigned, **UGX 4,250,000 remaining** |
| PRG-2026-002 Adjumani Shelter Support 2026 | programme amount UGX 9,000,000; UGX 300,000 per household. Partner linked, 6 households, ready for eligibility |
| PRG-2026-003 Bidibidi School Support 2026 | education support; rule *at least one child*. `UGA-00500001`, `-03`, `-05` — **also in PRG-2026-001**: one household, two programmes, two different benefits |
| PRG-2026-004 Bidibidi Elderly Support 2026 | elderly support (pension); rule *members aged 60+ ≥ 1*. `UGA-00500002` and `-06` (a member aged 70, a head aged 60), also in PRG-2026-001 |
| PRG-2026-005 Yumbe Emergency Food 2026 | cash for food, Jul 2026 – Jun 2027, Yumbe. **Empty on purpose**: try to enrol a PRG-2026-001 household and it is refused — the same benefit twice |
| Free for live use | see the table below |

### The demo data, and where it lives

Two files describe everything the mocks recognise. Edit a file, rebuild the mocks
(`./run.sh`, or `docker compose build mock-progres && docker compose up -d mock-ursb
mock-ngo-bureau mock-progres mock-ugpass`), and both the mocks and `./run.sh demo-seed`
follow. Each is also served as JSON, so you can read it during a demo:
`localhost:18102/__mock__/known-partners` and `localhost:18101/__mock__/known-ids`.

**NGO partners — `mocks/data/ngo_partners.json`**

| Partner | URSB no. | NGO Bureau permit | Checks say | In the demo |
|---|---|---|---|---|
| West Nile Relief Partners `PRT-412900` | `80020004412900` | `NGO/PMT/2024/2210` | COMPLIANT | seeded, validated, linked |
| Nile Hope Uganda `PRT-318742` | `80020003318742` | `NGO/PMT/2025/4418` | COMPLIANT | seeded, **pending** — validate it live |
| Yumbe Livelihoods Trust `PRT-988001` | `80020009988001` | `NGO/PMT/2022/0907` | **fails both** (dissolved, permit expired) | seeded, pending — reject it live |
| Kiryandongo Community Aid `PRT-733105` | `80020007733105` | `NGO/PMT/2025/5120` | COMPLIANT | **free** — register live |
| Arua Women's Development Trust `PRT-561230` | `80020005561230` | `NGO/PMT/2023/1180` | **fails the permit only** | free — shows one failed check is enough |
| Palabek Relief Initiative `PRT-644890` | `80020006644890` | `NGO/PMT/2026/6701` | COMPLIANT | free spare |
| Bidibidi Youth Empowerment `PRT-812045` | `80020008812045` | `NGO/PMT/2026/7322` | COMPLIANT | seeded, validated, linked — Bidibidi Zone 5 |

Each entry also carries the director, contact, operating area and sector to type on
the form. Any number not in the file fails its check, which is itself worth showing.

**Refugee households — `mocks/data/progres_individuals.json`** (166 IDs)

Every person needs their own ID (since 8 Dec 2026), so a household of four
takes four.

| ID range | Use |
|---|---|
| `UGA-00423318`, `UGA-00419907`, `UGA-00431145`, `UGA-00447781`, `UGA-00455012` | free, named cases (expiring ID, prior assistance, clean record) |
| `UGA-00402277` | **inactive in ProGres** — authenticates NO, nothing is saved |
| `UGA-00500001` … `UGA-00500024` | heads of the demo seed's households; already registered, refused as duplicates |
| `UGA-0051xxxx` | the other members of those households, one ID each; already registered |
| `UGA-00600001` … `UGA-00600060` | **free** — register households live |

Household size and composition are not taken from ProGres: the partner lists the
members on the form and RPCMS counts them — when the approved household is
ingested, not while the form is open. That is why the intake form has no
Household Composition section and the saved household record does.

**1 · Create a programme (2 min) — PBMS.** Programs › **Create Program**. Mnemonic
`PRG-2026-010`, description *Pagirinya Food Support*, status *Active*, Base Registry
**Refugee Household** — the *Refugee programme (RPCMS)* block appears. Dates, benefit
*Food (in kind)*, **programme amount** `3000000` (the budget for the whole programme),
target location *Pagirinya*. Save. Then, with the pencil, open PBMS's **Entitlement
Rules** tab and set the rule's **Amount** to `120000` — the amount PBMS gives each
eligible household. Point at the **Next step** line, the *Budget* block, and the
**Eligibility Rules** tab: rule 1 *households assigned to this programme* (locked) and
the default rule 2 *Household size at least 5* — open it: household field, comparison,
value, effect, and the SQL query PBMS's registry adapter runs.

**2 · Register a partner (3 min) — registry.** NGO Partners › ⋮ More › Intake Forms ›
`ngo_partner_intake`. Organisation *Kiryandongo Community Aid* → Next. Registration:
URSB `80020007733105`, permit `NGO/PMT/2025/5120` — the compliance and evidence fields
cannot be typed into → Next. Operating area: cascading West Nile › Adjumani ›
Pagirinya › Block A → Next → Submit.

**3 · Validate (1 min) — registry.** Tasks › Form Submissions › View details: the URSB and
NGO Bureau evidence is on screen → **Approve**. About 20 seconds later the partner is in
NGO Partners with *OPM validation: Validated*. (Approving a partner whose checks failed
records *Rejected* with the reason.)

**4 · (Sign the MoU — paused.)** Nothing to do: a validated, compliant partner with a
current permit can be linked straight away.

**5 · Link to the programme (1 min) — PBMS.** The programme › **Link partner**: the dialog
lists every partner with the reason it can or cannot be linked. Choose Kiryandongo →
Link partner.

**6 · Register households (3 min) — registry.** Refugee Households › ⋮ More › Intake Forms
› `refugee_household_intake`. Location West Nile › Adjumani › Pagirinya › Block A → Next.
Members: **Add Record** for each — a head (`UGA-00600041`) and four children
(`UGA-00600042` … `UGA-00600045`), each with their own ID → Next (ProGres authenticates
every one) → Submit, then approve it in Tasks. The record shows its own **Household ID**,
`HH-2026-…`, and the head's ID. Register a second, smaller one (`UGA-00600046` …
`UGA-00600048`, three members). To show the refusal, give one member `UGA-00402277`. Then ⋮ More › **Assign households**: choose
`PRG-2026-010`, tick both and **Enrol**. Their *Served by* reads *Kiryandongo…* — it is
linked to the programme and works in Block A, so nobody had to pick it. To show the
guard: pick a programme whose target area does not cover Pagirinya — neither household
is listed. To show the full-address rule: try to save a household at Pagirinya with no
block — the form refuses it.

**7 · Eligibility (2 min) — PBMS.** **Enrolment Cycles** › **Create New Cycle** for
`PRG-2026-010` → **View** → Create New Version. Within a minute the programme's
*Household results* tab shows each household, eligible or not, with ✓/✗ per rule.
Edit rule 2's value to *3* (Eligibility Rules tab), make a new version — no
duplicates. Set it back, make a new version, then approve it in **Approvals**.

**8–9 · Cycle and entitlements (2 min) — PBMS.** **Disbursement Cycles** › **Create New
Cycle**: schedule date 1 Nov 2026, cycle end 30 Nov 2026 → it reads *Awaiting approval*.
**View** → Create New Version; once PBMS has computed it, approve it in **Approvals** —
the cycle is now *Open for distribution*. The eligible household gets UGX 120,000; the
other gets nothing. "RPCMS records entitlements. It does not pay: the approved list
never gets a payment envelope."

**10 · Distribution: verify, distribute, receipt (3 min) — PBMS + eSignet.**
Needs `./run.sh esignet` (once, before the audience arrives) and `./run.sh scanner` in a
terminal of its own, next to the browser. In the cycle that is *Open for distribution* press
**Distribution**: one row per person who receives a share — the head, for a programme for
the whole household (*Who receives it* on the programme); every eligible member for a
group (children, adults…), each with their share. For a child, **Collected by** is an
adult of the household. Press **Verify** on the row; on the eSignet page type the
collector's ProGres ID → **Scan and Verify**. The scanner's terminal asks *Who is at the
scanner?*: type the same ID and press Enter (within ~26 s) — that is the person putting
their finger on it. **Allow** if asked. Back on the row: **Verified** (valid
30 min), with the BIMS reference. Hand over and press **Mark distributed**: the row is
**Distributed** and the A5 **receipt** opens (`RCPT-2026-…`, the child it was for and the
adult who collected). Then try another row and type someone else's ID in the scanner's
terminal: *Biometric authentication failed*. Full detail: `docs/kt/13-biometric-distribution-esignet.md`.

**Close:** PRG-2026-001 shows the finished state.

### Bulk household import from a CSV

For registering many households at once. Several gates, and an officer can see
what happened to every single entry before anything is registered.

**In the staff UI** — this is what to show. It is under **Import from file**,
in both places that menu appears:

* **Create new submission** on the submissions screen
  (`/intake-form/refugeehousehold`) → *Import from file*;
* the register's **⋯** menu on `/register/refugeehousehold` → *Import from file*.

Either one offers:

* **Upload and check a CSV** — the imports screen, also at
  <http://localhost:3000/en/rpcms-import>.
* **Download CSV template** — a starter file, generated from the intake form
  itself. **Optional**: a partner's own spreadsheet works just as well, whatever
  its column names.

On a batch's screen, in order down the page: the next step in one sentence, the
counts, the column-matching panel, the households table with each ProGres
answer, and the file line by line with the bad cells. Three buttons do the work,
each one household at a time with a **Stop**: *Authenticate with ProGres v4*,
*Register for approval*, then ***Approve and register***. **The programme is not
here** — households are enrolled afterwards, on the Assign households screen, and the partners
serving each household follow from its zone. **Every household's location must be a
zone** (region › district › settlement › zone): a settlement, a district or an empty
location is marked INVALID on this screen with the reason, before ProGres is asked.

**Approving is a step, and it is on this screen** (25 Nov 2026). A submitted
household is NOT in the register: it is an intake submission waiting for OPM,
exactly like a typed-in one, and until it is approved **the assignment screen
cannot see it** — which is what made an import look like it had silently done
nothing. The gate has not moved; the walk has. *Approve and register* decides
it here, through the platform's own approval service and with your own token,
so AWE records who approved and when (comment: *"Approved from the CSV import
screen"*), and the Tasks queue would have done exactly the same thing. The
*Waiting for approval* and *Approved · in the register* tiles, and each row's
status, say where the file stands. The register row appears a moment after the
decision, when AWE calls the registry back.

If the screens are not there, build them once: `./run.sh ui` (about a minute).

**The same thing on the command line:**

```bash
./run.sh import template > households.csv      # a starter file (optional)
./run.sh import fields                         # what a column can be matched to
# one line PER PERSON: a household is not valid without exactly one HEAD,
# and its size is counted from its members
./run.sh import upload     anyfile.csv         # ANY columns; suggests a mapping
./run.sh import columns    <batch>             # show the suggested mapping
./run.sh import columns    <batch> household_key="Household" individual_progres_id="ProGres No" sex=Gender ...
./run.sh import auth       <batch> --limit 5   # ProGres, one household (and its people) at a time
./run.sh import submit     <batch>             # register the authenticated ones
./run.sh import approve    <batch>             # refuses: an approval needs YOUR session
./run.sh import show       <batch>             # the table, any time
./run.sh import lines      <batch> --bad       # only the lines with a bad cell
```

The same thing over HTTP, in the staff API's own `/docs`, under
**`/rpcms-household-import`** — `template`, `fields`, `mappings`, `upload`,
`batches/{id}/columns` (GET and POST), `batches/{id}/households`,
`batches/{id}/authenticate`, `batches/{id}/submit`, `batches/{id}/approve`.
Every route needs `intakeSubmission:edit`; approving additionally needs AWE to
accept you as an approver for that policy, exactly as the Tasks queue does.

**What to point at in a demo.**

1. **The file keeps its own column names.** Upload a partner's real
   spreadsheet — `Household Ref`, `Full Name`, `Gender`, `Years` — and the
   matching screen points each field of the intake form at a column, with a
   sample of that column's values beside it. The suggestion is made from the
   field names and labels, and a file whose columns have been matched before
   comes back already done. **Nothing is validated until the mapping is
   applied**, and the mapping can be corrected and re-applied until something
   has been submitted.
2. **The rules come from the form, not from the importer.** Add a field to the
   intake form and it appears on the matching screen; its required flag, its
   allowed values and its format message are the form's own. That is why an
   error reads *"'M' is not one of the values Sex accepts: FEMALE, MALE"* and
   names the partner's own column, `Gender`.
3. `upload` **stores nothing a bad file could pollute.** A missing or misspelt
   column refuses the file whole, with the reason, and keeps no rows. Every
   other problem is reported *per line and per column* — "line 7
   [relationship_to_head] 'BOSS' is not a relationship" — so a partner can fix
   the spreadsheet rather than guess.
2. **One line per person, each with their own ProGres ID; a household column
   groups them** (since 8 Dec 2026). Since 10 Dec 2026 the household column
   is a **temporary label the officer makes up** — `HH-1`, `HH-2`, … — the
   same on each of the household's lines (`hh-1` and `HH-1` are the same
   household). It only groups them: it is never stored, and RPCMS issues the
   household its own ID (`HH-<year>-<n>`, shown as *Registered as*). A file
   that still puts one member's ProGres ID there imports as before. A person
   whose ID cell is empty is **left out**, and their line says so; the rest of
   the household goes ahead and is counted without them. A **head** with no ID
   refuses the household. Every file in `docs/demo_household_csv/` uses
   `HH-1`, `HH-2`, …; `data.csv` has a child with no ID, to show the left-out
   line.
2. The reference checks run **before ProGres is troubled**: an entry whose
   location is empty, unknown to Master Data, or **not a zone** (a settlement,
   a district or a region — the address must reach the 4th level, e.g.
   `UG-WN-YUM-BDB-Z1`), or with a person whose ID is already
   registered or already waiting for approval, is marked INVALID and never sent.
3. **The programme is NOT in the CSV, and is not asked for here at all.** A
   partner filling a spreadsheet in a settlement cannot know a PBMS programme
   code, and "is this partner linked to this programme" is not a question one
   cell can answer. More than that, one file is routinely split between several
   partners by location - and who serves a household follows from its zone and
   its programme's links anyway. The programme is set afterwards, over the
   register, on the **Assign households** screen below. A household lands in
   the register in no programme, and that is a legitimate state.
4. `auth` goes **one household at a time, in file order**, asking about **each
   person** in it. A NO for the head marks that household refused; a NO for
   anyone else leaves that person out; and it **carries on**. Use `--limit 5` to walk down the list in
   front of an audience. It is resumable: run it again and only the ones still
   waiting are asked.
6. **`PROGRES_UNAVAILABLE` is not `NOT_AUTHENTICATED`.** No answer is not a
   verdict on a refugee, so those stay retryable — which is also what makes the
   file checkable offline and authenticatable when there is signal.
6. `submit` creates **ordinary intake submissions** that wait for approval like
   any other. Nothing is registered by importing it. If a submission fails, the
   reason is recorded against that entry and the half-built draft is deleted.

**Ready-made files to import:** `docs/demo_household_csv/` has five clean
batches (37 households, one file per area: Bidibidi, Adjumani, Koboko, Nakivale,
Kyaka) and one file that fails on purpose, one household per refusal. Its
`README.md` says which is which. Their people use `UGA-00700001`–`UGA-00700153`.

ProGres IDs `UGA-00600001`–`UGA-00600060` are free (the older sample files in
`docs/demo_household_csv/` use `UGA-00600001`–`UGA-00600039`);
`UGA-00500001`–`UGA-00500024` and `UGA-0051xxxx` are already registered and will be refused as duplicates, which is worth showing
deliberately, and `UGA-00402277` is inactive, so ProGres answers NO.

### Enrolling households in programmes — several each, never the same benefit twice

This is where a registered household gets its programmes. **One screen**, in the
register's **⋯** menu on `/register/refugeehousehold` under **Assign
households**, or directly at <http://localhost:3000/en/rpcms-assign/programme>.
It has two modes: **Enrol households** and **Enrolled · withdraw**.

**A household may be in several programmes** (since 8 Dec 2026) — school
support for its children and an elderly pension for its grandmother at the same
time. What it may **not** have is the same benefit twice: enrolling is refused
when the household is already in another programme with the **same benefit
type** whose **dates overlap**. A later programme of the same benefit, after
the first has ended, is fine. The benefit type and dates are PBMS's own, so the
rule is checked against PBMS every time; if PBMS cannot be reached, enrolling is
refused rather than guessed.

**Leaving is a withdrawal, with a reason.** The enrolment is ended, not deleted:
who withdrew it, when and why are kept, and the household stays in its other
programmes. It can be enrolled again later.

**Nobody assigns a household to a partner** (since 8 Dec 2026). The partner
serving a household is *worked out*, every time it is shown: the partner PBMS
has linked to its programme **who works in its zone**. None means *"No partner
serves this location yet"* — a legitimate state, and the enrolment still goes
through.

**One partner per zone, across all programmes** (since 10 Dec 2026, OPM's
rule). Only one partner may ever work in a zone, whatever the benefit, so who
serves a household is never in question. Registering a partner in a zone
another partner already works in — or moving one there by a change request —
is refused with the other partner's name. A REJECTED partner holds no zone.
PBMS's *Link partner* dialog marks a partner whose zone is shared *Zone not its
own* and will not link it; two partners left in one zone from before the rule
show on the Assign screen as a red clash, and in PBMS *Served by* with a note,
until one is moved. Link or unlink a partner in PBMS
and who serves whom changes at once, with nothing reassigned. The household's
*partner* field now only records who registered it.

**Every household and every partner has a full address, down to the zone**
(region › district › settlement › zone). That is what makes the match
exact: a partner recorded as "West Nile" or a household recorded as "Yumbe"
could be anywhere. The intake form will not save a coarser location, a change
request cannot set one, and a CSV row with a settlement, a district or no
location at all is marked INVALID on the import screen with the reason. Older
records that stop above the zone are listed with a red note and refused by
the screen until a change request gives the zone.

`./run.sh demo-seed` leaves **ten households in no programme**
(`UGA-00500015`–`UGA-00500024`), all in Bidibidi zones: three in Zone 1, three
in Zone 2, one in Zone 3, two in Zone 4, one in Zone 5. `PRG-2026-001`
(target area Bidibidi) has two partners linked, **each in its own zone** —
`PRT-412900` in Zone 1 and `PRT-812045` in Zone 5 (until 10 Dec 2026 both were
in Zone 1; a re-seed moves `PRT-812045` if it is still there). `PRG-2026-002` (Adjumani) has **no
partner at all** yet. Five `PRG-2026-001` households are **also** in a second
programme: three in `PRG-2026-003` (school support) and two in `PRG-2026-004`
(elderly support). `PRG-2026-005` (Yumbe emergency food) is empty.

**What to point at.**

1. **The pool is the register, not a file.** It is every registered household,
   whatever brought it in; tick *Only households in no programme yet* to see
   the ten that are waiting. A CSV import is one way to fill it; the staff form
   is another.
2. **Choose the programme first.** The screen shows its benefit, its dates, its
   target area and its linked partners with where each one works, and lists
   only households inside the target area and not already in it — saying how
   many it left out and why.
3. **One household, several programmes.** Each row's *Programmes* column lists
   what the household is already in. Choose `PRG-2026-003`: `UGA-00500002`
   shows *PRG-2026-001, PRG-2026-004* and can still be enrolled — school support
   is a different benefit from food and from a pension.
4. **Never the same benefit twice.** Choose `PRG-2026-005` (cash for food in
   Yumbe, Jul 2026 – Jun 2027). Every `PRG-2026-001` household carries a red
   note — *already receives cash for food under PRG-2026-001 (2026-01-01 to
   2026-12-31)* — and enrolling one is refused with that reason. The ten
   households in no programme go through.
5. **The rule decides who qualifies, not the screen.** `PRG-2026-004`'s rule is
   *members aged 60+ ≥ 1*: the *People* column shows *N aged 60+*, and PBMS
   eligibility counts only those. A household without an elderly member can be
   enrolled but will be found not eligible — that is PBMS's decision, as for
   any rule.
6. **Served, and nobody yet, side by side.** With `PRG-2026-001` chosen and
   *Only households in no programme yet* ticked, each household's *Served by*
   column reads ahead of time: the three in Zone 1 say **West Nile Relief
   Partners**, the one in Zone 5 says **Bidibidi Youth Empowerment**, the other
   six say **No partner serves this location yet**. Enrol all ten: all ten go
   through, and the result says six of them have no partner yet.
7. **Withdraw, with a reason.** Switch to *Enrolled · withdraw*, choose
   `PRG-2026-001`, tick one household, type *Moved to Kiryandongo* and
   withdraw. It leaves that programme only; its other programmes are untouched,
   and the trail keeps who, when and why.
8. **The location filter looks down.** Filter on *Bidibidi*: every zone in it.
   Filter on *Bidibidi Zone 1*: those three only.
9. **A partner follows the link, not the household.** Validate *Nile Hope
   Uganda* (`PRT-318742`, works in Zone 2) and link it to `PRG-2026-001` in
   PBMS: reload, and the three Zone 2 households are now served by it — nothing
   was reassigned. Unlink it and they are back to *no partner yet*; PBMS
   allows the unlink and says how many households that leaves without one.
10. **The target area is still enforced.** Pick `PRG-2026-002` (Adjumani):
    none of the ten is listed, and the screen says ten are outside its target
    area. The server checks the same rule on every household it is sent, so
    the CLI and the API cannot get round it.
11. **Partial refusal is normal, and it is not a failure.** Each household is
    judged on its own; one refused (incomplete address, outside the target
    area, already in that programme, the same benefit twice) does not hold up
    the rest.
12. **PBMS sees it immediately.** Open `PRG-2026-001` in PBMS: its household
    count has gone up by ten and its *next step* asks for eligibility to be
    re-run. Results and entitlements gain a **Served by** column, worked out the
    same way; *Registered by* is still there, hidden by default.
13. **Nothing here is a payment.** Enrolment records which programmes a
    household is in. Eligibility, cycles and entitlements stay in PBMS, and
    RPCMS still approves no disbursement list.

The same on the command line:

```bash
./run.sh assign overview
./run.sh assign programmes                         # benefit, dates, target area, linked partners
./run.sh assign partners                           # where each works, and why one may not
./run.sh assign pool --for PRG-2026-001 --none     # in no programme yet, with who would serve each
./run.sh assign pool --for PRG-2026-005            # the same benefit twice is flagged
./run.sh assign pool --at UG-WN-YUM-BDB-Z1         # the location filter (looks down)
./run.sh assign to-programme PRG-2026-001 --all --none   # enrol the waiting ones
./run.sh assign enrolled PRG-2026-003              # who is in a programme
./run.sh assign withdraw PRG-2026-001 UGA-00500015 --reason "Moved to Kiryandongo"
./run.sh assign history                            # enrolled and withdrawn, by whom, why
```

Over HTTP it is `/rpcms-assignment/*` in the staff API's `/docs`: `overview`,
`partners`, `locations`, `programmes`, `households`, `assign-programme`,
`withdraw-programme`, `history`. Reads need `register:view`, writes also
`changeRequest:create`.

### If something goes wrong on the day

| Symptom | Fix |
|---|---|
| Programme / partner dropdown on the household form is empty | in PBMS the programme must be Active and have a linked partner; then `./run.sh pbms` (re-publishes the lists) |
| Household form: "PBMS cannot be reached" | `./run.sh pbms` |
| Eligibility stays *evaluating* | `docker logs refugee-pbms-celery-beat` — beat must be running |
| :3000 shows old form labels or `SYS-ERR-001` after `./run.sh seed` | the staff API caches forms; `./run.sh seed` restarts it |
| An approved intake does not appear in the register | celery beat ingests every ~20 s: `docker logs refugee-registry-celery-beat` |
| Location dropdowns are empty | `./run.sh seed-master-data` |
| Register *Export* → **Download** opens a page that cannot be reached (`minio`) | The RPCMS UI is not the one on :3000, or is older than 9 Dec 2026: `./run.sh ui`. The platform's own UI links to MinIO's in-network address, which a browser cannot open |
| ProGres refuses every ID | `curl -X POST localhost:18101/__mock__/reset` |
| :3000 login fails | the `/etc/hosts` keycloak line (§2) |
| **Import from file** says "No options available", or the import entries vanished | the platform's stock UI is on :3000 instead of the RPCMS one. `./run.sh status` says which. Fix: `./run.sh ui` the first time (about a minute); after that `./run.sh` keeps the RPCMS UI itself |
| Assignment screen: "PBMS could not be reached" (no programmes, or no *Served by*) | `./run.sh pbms` — a programme, its target area and its partners are PBMS's to answer, never typed |
| Import screen: **AWE_BEARER_TOKEN_REQUIRED** on *Register for approval* | the approval request is started with your own staff token. Submit from the staff UI while logged in — `./run.sh import submit` has no session and will say so. If it appears in the UI, the staff API predates the fix: rebuild it (`docker compose -f docker-compose.yaml build staff-api && docker compose -f docker-compose.yaml up -d staff-api`) |
| A household says SUBMIT_FAILED | the reason is on its row in the households table. Fix what it names and press *Register for approval* again — a failed household stays submittable |
| Assignment screen: a programme is missing from the dropdown | it is not ACTIVE, has ended, or has no `target_registry = refugee_household`; one with no target area is listed but refused |
| Assignment screen: every household says *No partner serves this location yet* | No partner linked to that programme works in that zone. Link one in PBMS (step 5); the assignment itself does not need it |
| Assignment screen: a household is refused as *its address stops at …* | It was recorded before addresses had to reach the zone. Give it the zone with a change request, then assign it |
| Assignment screen: every household is refused as outside the target area | The programme's target area is set beside where the households are. Check it in PBMS |
| Assignment screen: a household is refused as *already receives … under PRG-…* | Working as intended: it is in another programme with the same benefit type and overlapping dates. Withdraw it from that one first (with a reason) if it really should move |
| Enrolling is refused with *the same benefit twice cannot be checked* | PBMS could not be reached, so the rule could not be checked. `./run.sh pbms`, then try again |
| A change request moving a household is refused: *Withdraw it from … first* | The new zone is outside a running programme's target area. Withdraw it from that programme on the Assign households screen, then raise the change again |
| PBMS eligibility finds no households after the upgrade | The scope rule must read `enrolled_in`, not `programme_code`: `./run.sh pbms` upgrades the module to 17.0.1.0.3, which rewrites it; the registry backfills the enrolments on start |

---

## 7. Mocked vs real

| System | In the demo |
|---|---|
| **OpenG2P PBMS 4.0.0-rc.22** | **REAL** — programmes, agencies, rules, cycles, eligibility and entitlement computation; RPCMS screens are an addon inside it |
| **OpenG2P registry 1.2.2** | **REAL** — registers, intake forms, AWE approvals, change requests, Master Data, Keycloak |
| UNHCR ProGres v4 | MOCK — authentication only (Yes/No, reference, time) |
| **MOSIP eSignet 1.8.0** | **REAL** (`./run.sh esignet`) — the biometric login at distribution, with MOSIP's own mock plugin |
| UNHCR BIMS | MOCK — biometric match behind eSignet; FICTIONAL templates; returns match + reference only |
| Biometric scanner (SBI) | MOCK — MOSIP MockMDS; its terminal asks who is at the scanner and sends that person's SYNTHETIC record; nothing is captured |
| URSB | MOCK — company registration check |
| NGO Bureau | MOCK — permit check and expiry |
| UGPass | not used — the MoU is out of the flow (paused, code kept) |
| G2P Bridge / payments | ABSENT by design |

---

## 8. Known limitations

* **Household members hold per-person data** (name, sex, age, relationship), at the
  client's request. Captured by the partner, never copied from ProGres. **Fictional data
  only** until consent is settled with OPM and UNHCR.
* **The programme is not on the household form at all** (25 Nov 2026). It is set on the
  Assign households screen only, and shown read-only on the record. **No partner is
  assigned at all** (8 Dec 2026): the partners serving a household are worked out from
  its programme's links and its zone, never stored; the assignment trail records who
  served it at the time.
* **A household may be in several programmes, never two of the same benefit type
  whose dates overlap** (8 Dec 2026). "Same benefit" is PBMS's benefit type, so two
  programmes that both give food but are recorded under different types are not
  caught — that is a matter of setting the programmes up consistently. The old
  `programme_code` column on the household is kept but no longer read.
* **Withdrawing is on the screen only for active programmes.** A household still
  enrolled in a programme that has ended is withdrawn with `./run.sh assign withdraw`
  or the API.
* **One zone per partner.** A partner working in two zones is not modelled yet.
* **One partner per zone, across all programmes** (10 Dec 2026). Not per programme:
  a zone's partner is the only one there whatever the benefit. If OPM later wants a
  different partner per benefit in one zone, `zone_holders` (registry) and
  `zone_rivals` (PBMS) are the two places to change.
* **Validation is the intake approval.** There is no separate "validate" button in the
  platform UI; a partner whose checks fail cannot become VALIDATED either way.
* **Entitlement amounts are read from PBMS's database** (read-only): PBMS 4.0.0-rc.22 has
  no API that returns them.
* **One flat amount per household per cycle.** PBMS supports multipliers; not exposed yet.
* **The budget is RPCMS's own.** PBMS has no field for a programme total, so the
  *programme amount*, *assigned so far* and *remaining* live in the addon. Only
  entitlements still `assigned` count — one superseded by a later run does not.
* **Over-commitment shows, it never blocks.** Entitlements beyond the programme amount
  are recorded and the *Budget* block says so: whether a programme may be over-committed is OPM policy and
  is not settled, and RPCMS pays nothing either way. The one guard that does block is a
  per-household amount larger than the whole programme amount.
* **PBMS's own rule tabs are the one place for rules and the amount** (18 Dec 2026).
  Until then the addon kept its own copy and rewrote PBMS's rules from it, and the two
  drifted. Now the programme page only reads them. For a refugee programme the addon
  keeps rule 1 locked, makes every other rule narrow it (no *Union*), and allows one
  entitlement rule whose multiplier is a recipients field or empty.
* **Rule fields:** household size, children, female members, male members, members aged 60+.
* **Base Registry offers only *Refugee Household*.** Upstream PBMS also ships farmer,
  household and disability registers; they were removed from this fork, with their
  models, views and Registry Models menus. Nothing in RPCMS could use them, and a
  programme pointed at one would have had no data behind it.
* **Assigning an entitlement does not write the assistance ledger, and neither does a
  distribution recorded in PBMS** (3 / 10 Dec 2026). **Mark distributed** marks the PBMS
  distribution line *Distributed* only: the AMP *delivered* figure and the cross-partner duplicate rule read
  the registry's ledger, which PBMS does not write. Open decision — see
  `docs/kt/13-biometric-distribution-esignet.md`.
* **Biometric authentication is mocked behind a real eSignet.** BIMS and the scanner are
  mocks; captures are not encrypted; the 30-minute validity is a placeholder.
* **Upstream PBMS bug fixed only in our fork:** `pbms-connectors`' `_combine_db` failed for
  any programme with three or more eligibility rules. Fixed in `../rpcms-pbms` with a test;
  worth reporting to OpenG2P.
* **Tab labels show as keys** (`partner_details`): the extension ships no UI translations.
