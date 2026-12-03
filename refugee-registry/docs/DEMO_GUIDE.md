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
   6 Register households    intake form + members     7 Run / approve eligibility
                                                      8 Cycles  Draft→Active→Closed
                                                      9 Assign entitlements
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
| `./run.sh assign ...` | assigning registered households — `overview`, `partners`, `locations`, `pool`, `to-partner`, `programmes`, `held`, `to-programme`, `history` |
| `./run.sh reset-demo` | shows what a reset would remove — changes nothing |
| `./run.sh reset-demo --yes` | removes the demo data so the demo can be run again from nothing |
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
| 127.0.0.1:4501 | MOCK biometric scanner (SBI) | `/` — choose who is "at the scanner" |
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
select h.progres_id, h.programme_code, h.registered_by_partner, h.household_size, count(m.*)
  from g2p_register_refugee_households h
  left join g2p_register_household_members m on m.link_internal_record_id = h.internal_record_id
 group by 1,2,3,4;
-- pbms: per-household results and entitlements
select p.program_mnemonic, r.household_ref, r.eligible, r.explanation
  from g2p_refugee_eligibility_result r join g2p_program_definition p on p.id = r.program_id;
select c.rpcms_name, e.household_ref, e.amount, e.state
  from g2p_refugee_entitlement e join g2p_disbursement_cycle c on c.id = e.cycle_id;
```

---

## 5. The end-to-end flow

**Getting around (since 25 Nov 2026).** The header on every page of :3000 carries
*Households · Partners · Import · Assign ▾ · Approvals ▾* — the registers, the CSV
import, the two assignment screens and the approval queues, in the order the flow
uses them. The register ⋯ menus still lead to the same places.

Every step checks the one before it. A blocked step says why, on screen.

| # | Step | Screen | Enforced by | Written |
|---|---|---|---|---|
| 0 | Record the donor commitment | PBMS › **AMP** › **New** | addon (`amp_record.py`) | an AMP record: donor (typed) and commitment. The reference `AMP-UG-<year>-NNNNN` is generated on save. Nothing else is entered — what is assigned and what is delivered appear on the record by themselves |
| 1 | Create programme | PBMS › Programs › **Create Program**, Base Registry *Refugee Household* | addon (`program.py`) | programme + RPCMS fields. **Funding**: one committed AMP record, which sets the **programme amount** (the budget) and the donor — both read-only from then on; the **amount per household** is set in the Cycles & entitlements tab. Automatically: approval stage per cycle type, benefit code `<code>-BEN`, programme benefit code, entitlement rule `<code>-ENT` (quantity = amount per household), default rule *household size > 4*, compiled PBMS eligibility rules. Programme published to Master Data |
| 2 | Register NGO partner | :3000 › NGO Partners › ⋮ More › Intake Forms › `ngo_partner_intake` | intake hook | URSB + NGO Bureau checks run as the section saves; compliance, evidence and location codes stored; partner reference `PRT-<last six URSB digits>` derived; validation `PENDING` |
| 3 | Validate NGO | :3000 › Tasks › Form Submissions › View details › **Approve** / **Reject** | domain service `post_ingest` | approved + checks passed → **VALIDATED** (reviewer, time); approved + checks failed → **REJECTED** with the reason; rejected → never enters the register |
| 4 | ~~Sign MoU~~ — **paused** | — | — | **Out of the flow since 25 Nov 2026**: RPCMS cannot hold a signed MoU. The section is on no form or record and the partner gate no longer asks for one. The code is kept, switched off by `MOU_REQUIRED = False` in the registry (`domain_services.py`) and in PBMS (`rpcms_db.py`) — see *Paused, not deleted* below |
| 5 | Link partner | PBMS › the programme › **Link partner** | addon (link gate on create) | `g2p.agency` + `g2p.agency.program.benefit.codes`; only VALIDATED + compliant + current permit, on any path. Partner list republished to Master Data |
| 6 | Register households | :3000 › Refugee Households › ⋮ More › Intake Forms › `refugee_household_intake` (or **Import from file**); then approve | intake hook + domain services | Three sections: **ID** (ProGres v4 authentication), **location**, **members** (exactly one head). No programme and no partner — both are set afterwards on the **Assign households** screens, which check the partner's standing and the programme's target area. On approval: household + members; size and composition calculated from the members. The record shows the programme and partner **read-only** |
| 7 | Run eligibility | PBMS › the programme › **Run eligibility**, **Refresh results**, **Approve eligibility** | addon + PBMS celery | new PBMS enrolment cycle + list; PBMS's worker evaluates the rules against the registry; per-household result with the reason for each rule (UNIQUE per household); approval locks the list for cycles |
| 8 | Create cycle | PBMS › the programme › **Cycles & entitlements** › Add a line; **Activate**, later **Close** | addon (`disbursement_cycle.py`) | PBMS disbursement cycle; Draft → Active → Closed; one active per programme; must lie within the programme's dates; needs approved eligibility |
| 9 | Assign entitlements | same tab › **Assign entitlements**, **Refresh** | addon + PBMS celery | disbursement-stage list; PBMS computes entitlements; recorded per (cycle, household), eligible households only; **assigned and remaining** update on the programme; the list is **never approved**, so no envelope and no G2P Bridge |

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

**Unlink** is on each row of the *Partners* tab. It is **refused while that
partner still serves households under that programme** — their register rows
carry the pair, and removing the link underneath them would leave the registry
pointing at a partner the programme no longer has. Move them on the
*Assign households* screens first.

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
| **Amount per household** | **Cycles & entitlements** tab, *Entitlement rule* | What one eligible household is entitled to in a cycle | Written to the PBMS entitlement rule `<code>-ENT` and to the programme benefit code's `max_quantity` |

The *Budget* block on the programme page then tracks the two against each other:

* **Assigned so far** — every entitlement still `assigned`, across all cycles. An
  entitlement superseded by a later run no longer counts.
* **Remaining** — programme amount minus assigned.
* a line in plain words, e.g. *UGX 750,000 of UGX 5,000,000 assigned, UGX 4,250,000
  left — enough for 28 more households at UGX 150,000 each.*

Two guards, deliberately different in strength:

* **Blocked:** an amount per household larger than the whole programme amount.
* **Warned, not blocked:** an assignment that would take the programme over its
  amount. It is recorded, with a warning naming the figures. Whether OPM allows a
  programme to be over-committed is a policy question that is still open, and RPCMS
  makes no payment either way.

Changing the amount per household and pressing **Assign entitlements** again
replaces the amounts in that cycle; it never duplicates them.

### The AMP record: where the money comes from, and where it went

A programme does not have a budget of its own. It draws on **one AMP record** —
a donor commitment — and the programme amount *is* that commitment. The AMP
screen is PBMS › **AMP**, next to Programs.

* **The list** shows four columns: reference, donor, commitment, status. Nothing
  about spending. That is a question about one record, so it is answered on the
  record.
* **The record** shows *committed by donor*, *assigned to households*, *recorded
  as delivered* and *still uncommitted*, with the programme drawing on it
  underneath, and one line in plain words tying them together.
* **New** asks two things: a donor name and an amount. The donor is typed, not
  picked from a list — OPM has no donor list and a new donor can appear at any
  time. That name is what the programme then shows as its donor.

Three rules the screens enforce:

* **One AMP record funds one programme** (a UNIQUE index, not a convention). Pick
  a record already in use and PBMS refuses, naming the programme spending it.
* **Only a *committed* record can fund a programme**, and a record in use cannot
  be deleted, closed or put back to draft.
* **A programme can never budget more than the commitment.** The budget is
  written from the record, and raising it by hand is refused.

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
* **Every refugee programme's rule 1 is its scope**, `[('programme_code', '=', <code>)]`;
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
  ("already registered as UGA-00423318", "already on an unfinished form"). It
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
* **Household form:** ID, cascading location, members — nothing else. ProGres result
  read-only; composition calculated from the members list. The ID expiry date and the
  programme/partner pair are not on the form (see *Paused, not deleted* and step 6).
* **Household Composition is on the record, not the form.** The counts are made
  from the members list when the household is ingested, so on the intake form
  the section could only ever be four labels above four empty boxes. It now
  appears on the saved household instead, filled in. Nobody types a household
  size in RPCMS.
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
| Bidibidi Youth Empowerment `PRT-812045` | `80020008812045` | `NGO/PMT/2026/7322` | COMPLIANT | free spare |

Each entry also carries the director, contact, operating area and sector to type on
the form. Any number not in the file fails its check, which is itself worth showing.

**Refugee households — `mocks/data/progres_individuals.json`** (46 IDs)

| ID range | Use |
|---|---|
| `UGA-00423318`, `UGA-00419907`, `UGA-00431145`, `UGA-00447781`, `UGA-00455012` | free, named cases (expiring ID, prior assistance, clean record) |
| `UGA-00402277` | **inactive in ProGres** — authenticates NO, nothing is saved |
| `UGA-00500001` … `UGA-00500014` | used by the demo seed; already registered, refused as duplicates |
| `UGA-00600001` … `UGA-00600020` | **free** — register households live |

Household size and composition are not taken from ProGres: the partner lists the
members on the form and RPCMS counts them — when the approved household is
ingested, not while the form is open. That is why the intake form has no
Household Composition section and the saved household record does.

**1 · Create a programme (2 min) — PBMS.** Programs › **Create Program**. Mnemonic
`PRG-2026-010`, description *Pagirinya Food Support*, status *Active*, Base Registry
**Refugee Household** — the *Refugee programme (RPCMS)* block appears. Dates, benefit
*Food (in kind)*, **programme amount** `3000000` (the budget for the whole programme),
target location *Pagirinya*. Save. Then open **Cycles & entitlements** and set
**amount per household** to `120000` — that is the entitlement rule PBMS applies to each
eligible household. Point at the **Next** banner, the *Budget* block on the first tab,
and the generated default rule *household size > 4*.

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
› `refugee_household_intake`. ID `UGA-00600001` → Next (ProGres authenticates). Location
West Nile › Adjumani › Pagirinya › Block A → Next. Members: **Add Record** for each — a head
and four children → Next → Submit, then approve it in Tasks. Register a second, smaller one
(`UGA-00600002`, three members). Then ⋮ More › **Assign households**: put both with
*Kiryandongo…* (to a partner), then under `PRG-2026-010` (to a programme). To show the
guard: pick a programme whose target area does not cover Pagirinya — each household is
refused by name.

**7 · Eligibility (2 min) — PBMS.** The programme › **Run eligibility** → **Refresh
results** after a few seconds: *Household results* shows each household, eligible or not,
with ✓/✗ per rule. Edit the rule to *greater than 2* (Eligibility rules tab), run again —
no duplicates. Set it back, run, then **Approve eligibility**.

**8–9 · Cycle and entitlements (2 min) — PBMS.** *Cycles & entitlements* › Add a line:
name `2026-11`, start and end → Save → **Activate** → **Assign entitlements** →
**Refresh**. The eligible household gets UGX 120,000; the other gets nothing. "RPCMS
records entitlements. It does not pay: a refugee disbursement list cannot be approved."

**10 · Distribution: biometric authentication and handover (3 min) — PBMS + eSignet.**
Needs `./run.sh esignet` (once, before the audience arrives). Open
**http://127.0.0.1:4501/** in another tab and put a household's ProGres ID "at the
scanner". In the active cycle, press **Authenticate** on that household's row. On the
eSignet page type the same ID → **Scan and Verify** → **Allow**. Back on the cycle the row
says **Authenticated** (valid 30 min), with the BIMS reference. Hand over and press
**Record handover**: **Collected**. Then put someone else at the scanner and try another
household: *Biometric authentication failed*. Full detail:
`docs/kt/13-biometric-distribution-esignet.md`.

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
*Register for approval*, then ***Approve and register***. **The programme and the
partner are not here** — they are assigned afterwards, on their own screens.

**Approving is a step, and it is on this screen** (25 Nov 2026). A submitted
household is NOT in the register: it is an intake submission waiting for OPM,
exactly like a typed-in one, and until it is approved **the assignment screens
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
./run.sh import columns    <batch> progres_id="Household Ref" sex=Gender ...
./run.sh import auth       <batch> --limit 5   # ProGres, one ID at a time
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
2. The reference checks run **before ProGres is troubled**: an entry whose
   location Master Data does not know, or whose ID is already registered or is
   already waiting for approval, is marked INVALID and never sent.
3. **The programme is NOT in the CSV, and is not asked for here at all.** A
   partner filling a spreadsheet in a settlement cannot know a PBMS programme
   code, and "is this partner linked to this programme" is not a question one
   cell can answer. More than that, one file is routinely split between several
   partners by location - so who serves a household is decided afterwards, over
   the register, on the **assignment** screens below. A household lands in the
   register with no partner and no programme, and that is a legitimate state.
4. `auth` goes **one household at a time, in file order**, and an answer of NO
   marks that one and **carries on**. Use `--limit 5` to walk down the list in
   front of an audience. It is resumable: run it again and only the ones still
   waiting are asked.
6. **`PROGRES_UNAVAILABLE` is not `NOT_AUTHENTICATED`.** No answer is not a
   verdict on a refugee, so those stay retryable — which is also what makes the
   file checkable offline and authenticatable when there is signal.
6. `submit` creates **ordinary intake submissions** that wait for approval like
   any other. Nothing is registered by importing it. If a submission fails, the
   reason is recorded against that entry and the half-built draft is deleted.

ProGres IDs `UGA-00600001`–`UGA-00600020` are free; `UGA-00500001`–`UGA-00500024`
are already registered and will be refused as duplicates, which is worth showing
deliberately, and `UGA-00402277` is inactive, so ProGres answers NO.

### Assigning households: to a partner, then to a programme

This is where a registered household gets an NGO and a programme. Two screens,
in the register's **⋯** menu on `/register/refugeehousehold` under **Assign
households**, or directly:

* <http://localhost:3000/en/rpcms-assign/partner>
* <http://localhost:3000/en/rpcms-assign/programme>

`./run.sh demo-seed` leaves **ten households deliberately unassigned**
(`UGA-00500015`–`UGA-00500024`) and two partners that may operate, both linked
to `PRG-2026-001`: `PRT-812045` works in **Bidibidi**, `PRT-412900` across the
**whole West Nile region**. That is the whole demonstration, ready to run.

**A partner only takes households inside its operating area** (since 25 Nov
2026): at that place or below it. Not above it — a household recorded only as
"Yumbe" might be anywhere in Yumbe, so it is not known to be inside a Bidibidi
partner. The screen lists only what the chosen partner may take and says how
many others it left out; the server checks the same rule on every household it
is sent, so no other path (the CLI, the API) can get round it.

**What to point at.**

1. **The pool is the register, not a file.** It is every household with no
   partner, whatever brought it in. A CSV import is one way to fill it; the
   staff form is another.
2. **A partner sees only its own area.** Choose *Bidibidi Youth Empowerment*
   (`PRT-812045`): eight households are listed, and the screen says **2 more are
   recorded outside it, or too coarsely to know** — the two recorded only as
   "Yumbe". The location filter now offers only Bidibidi and the zones in it.
3. **The location filter still looks both ways, inside that area.** Filter on
   *Bidibidi Zone 1*: the two households in Zone 1 **plus** the three recorded
   only as "Bidibidi", because a household entered at the settlement belongs to
   every zone inside it. Real files are uneven; a filter that only looked
   downwards would hide most of the work.
4. **Assign, and the list shrinks.** Assign those five to `PRT-812045`. The
   other five — two more in Bidibidi zones and the two Yumbe-only ones — go to
   `PRT-412900`, which works across West Nile. Two partners, one pool, split by
   where each one works — that is coordination.
5. **A blocked partner refuses the whole run, with the reason.** Pick *Nile
   Hope Uganda*: *"may not operate: not validated by OPM (pending). Nothing
   was assigned."* It is still in the list, on purpose
   — hiding it would send an officer hunting.
6. **Then the programme.** Choose the partner first; the programme list is
   whatever PBMS has linked it to, and its target area is shown. Choosing a
   programme the partner is not linked to is refused by name, with what it IS
   linked to.
7. **Partial refusal is normal, and it is not a failure.** Register
   `PRT-412900`'s five under `PRG-2026-001` and three go through; the two
   recorded only as "Yumbe" are refused individually — *"outside
   PRG-2026-001's target area (West Nile › Yumbe › Bidibidi)"* — because
   nothing in their record says they are inside it. The other three are not
   held up by them. (`PRT-812045`'s five all go through: they are in Bidibidi.)
8. **PBMS sees it immediately.** Open `PRG-2026-001` in PBMS: its household
   count has gone from 8 to 16 and its *next step* asks for eligibility to be
   re-run. Eligibility is scoped by `programme_code` on the register, so
   assigning here is what feeds it.
9. **Nothing here is a payment.** Assignment records who serves whom.
   Eligibility, cycles and entitlements stay in PBMS, and RPCMS still approves
   no disbursement list.

The same on the command line:

```bash
./run.sh assign overview
./run.sh assign partners                       # with the reason a partner may not work
./run.sh assign pool --at UG-WN-YUM-BDB-Z1     # the filter, both ways
./run.sh assign to-partner PRT-812045 --at UG-WN-YUM-BDB-Z1 --all   # the two Yumbe-only ones are refused by name
./run.sh assign programmes PRT-812045          # what PBMS lets it register under
./run.sh assign held  PRT-812045               # its households with no programme
./run.sh assign to-programme PRT-812045 PRG-2026-001 --all
./run.sh assign history
```

Over HTTP it is `/rpcms-assignment/*` in the staff API's `/docs`: `overview`,
`partners`, `locations`, `households`, `partners/{ref}/programmes`,
`assign-partner`, `assign-programme`, `history`. Reads need `register:view`,
writes also `changeRequest:create`.

### If something goes wrong on the day

| Symptom | Fix |
|---|---|
| Programme / partner dropdown on the household form is empty | in PBMS the programme must be Active and have a linked partner; then `./run.sh pbms` (re-publishes the lists) |
| Household form: "PBMS cannot be reached" | `./run.sh pbms` |
| Eligibility stays *evaluating* | `docker logs refugee-pbms-celery-beat` — beat must be running |
| :3000 shows old form labels or `SYS-ERR-001` after `./run.sh seed` | the staff API caches forms; `./run.sh seed` restarts it |
| An approved intake does not appear in the register | celery beat ingests every ~20 s: `docker logs refugee-registry-celery-beat` |
| Location dropdowns are empty | `./run.sh seed-master-data` |
| ProGres refuses every ID | `curl -X POST localhost:18101/__mock__/reset` |
| :3000 login fails | the `/etc/hosts` keycloak line (§2) |
| **Import from file** says "No options available", or the import entries vanished | the platform's stock UI is on :3000 instead of the RPCMS one. `./run.sh status` says which. Fix: `./run.sh ui` the first time (about a minute); after that `./run.sh` keeps the RPCMS UI itself |
| Assignment screen: "PBMS could not be reached, so the programmes this partner serves cannot be listed" | `./run.sh pbms` — a programme and its link are PBMS's to answer, never typed |
| Import screen: **AWE_BEARER_TOKEN_REQUIRED** on *Register for approval* | the approval request is started with your own staff token. Submit from the staff UI while logged in — `./run.sh import submit` has no session and will say so. If it appears in the UI, the staff API predates the fix: rebuild it (`docker compose -f docker-compose.yaml build staff-api && docker compose -f docker-compose.yaml up -d staff-api`) |
| A household says SUBMIT_FAILED | the reason is on its row in the households table. Fix what it names and press *Register for approval* again — a failed household stays submittable |
| Assignment screen: programme dropdown says PBMS has linked this partner to no active programme | Link it in PBMS (step 5), or the programme is not ACTIVE / has ended / has no `target_registry = refugee_household` |
| Assignment screen: every household is refused as outside the target area | The programme's target area is set above or beside where the households are. Check it in PBMS, and remember a household recorded only at district level is not *inside* a settlement |

---

## 7. Mocked vs real

| System | In the demo |
|---|---|
| **OpenG2P PBMS 4.0.0-rc.22** | **REAL** — programmes, agencies, rules, cycles, eligibility and entitlement computation; RPCMS screens are an addon inside it |
| **OpenG2P registry 1.2.2** | **REAL** — registers, intake forms, AWE approvals, change requests, Master Data, Keycloak |
| UNHCR ProGres v4 | MOCK — authentication only (Yes/No, reference, time) |
| **MOSIP eSignet 1.8.0** | **REAL** (`./run.sh esignet`) — the biometric login at distribution, with MOSIP's own mock plugin |
| UNHCR BIMS | MOCK — biometric match behind eSignet; FICTIONAL templates; returns match + reference only |
| Biometric scanner (SBI) | MOCK — the operator chooses who is "at the scanner"; nothing is captured |
| URSB | MOCK — company registration check |
| NGO Bureau | MOCK — permit check and expiry |
| UGPass | not used — the MoU is out of the flow (paused, code kept) |
| G2P Bridge / payments | ABSENT by design |

---

## 8. Known limitations

* **Household members hold per-person data** (name, sex, age, relationship), at the
  client's request. Captured by the partner, never copied from ProGres. **Fictional data
  only** until consent is settled with OPM and UNHCR.
* **Programme and partner are not on the household form at all** (25 Nov 2026). They are
  set on the Assign households screens only, and shown read-only on the record.
* **Validation is the intake approval.** There is no separate "validate" button in the
  platform UI; a partner whose checks fail cannot become VALIDATED either way.
* **Entitlement amounts are read from PBMS's database** (read-only): PBMS 4.0.0-rc.22 has
  no API that returns them.
* **One flat amount per household per cycle.** PBMS supports multipliers; not exposed yet.
* **The budget is RPCMS's own.** PBMS has no field for a programme total, so the
  *programme amount*, *assigned so far* and *remaining* live in the addon. Only
  entitlements still `assigned` count — one superseded by a later run does not.
* **Over-commitment warns, it never blocks.** Assigning more than the programme amount
  is recorded with a warning: whether a programme may be over-committed is OPM policy and
  is not settled, and RPCMS pays nothing either way. The one guard that does block is a
  per-household amount larger than the whole programme amount.
* **PBMS's own Entitlement Rules tab is hidden for refugee programmes**, as its Eligibility
  Rules tab already was. Editing the raw rule there left it disagreeing with the amount on
  screen, and PBMS then computed the stale figure. The addon rewrites the rule from the
  amount per household, and re-asserts it on every **Assign entitlements**.
* **Rule fields:** household size, children, female members, male members.
* **Base Registry offers only *Refugee Household*.** Upstream PBMS also ships farmer,
  household and disability registers; they were removed from this fork, with their
  models, views and Registry Models menus. Nothing in RPCMS could use them, and a
  programme pointed at one would have had no data behind it.
* **Assigning an entitlement does not write the assistance ledger, and neither does a
  handover recorded in PBMS** (3 Dec 2026). **Record handover** marks the PBMS entitlement
  *Collected* only: the AMP *delivered* figure and the cross-partner duplicate rule read
  the registry's ledger, which PBMS does not write. Open decision — see
  `docs/kt/13-biometric-distribution-esignet.md`.
* **Biometric authentication is mocked behind a real eSignet.** BIMS and the scanner are
  mocks; captures are not encrypted; the 30-minute validity is a placeholder.
* **Upstream PBMS bug fixed only in our fork:** `pbms-connectors`' `_combine_db` failed for
  any programme with three or more eligibility rules. Fixed in `../rpcms-pbms` with a test;
  worth reporting to OpenG2P.
* **Tab labels show as keys** (`partner_details`): the extension ships no UI translations.
