# 07 — PBMS: execution traces

`addon/` = `rpcms-pbms/odoo/g2p_refugee_programme/`. Odoo actions run in
`refugee-pbms-odoo` (logs: `docker logs refugee-pbms-odoo`). Background work
runs in `refugee-pbms-celery-beat` and `refugee-pbms-celery-worker`.

---

## Trace 0 — Step 0: record a donor commitment (AMP)

```
Odoo › AMP › New        (donor, commitment — that is the whole form)
└─ addon/models/amp_record.py  G2PAmpRecord.create(vals_list)
   ├─ name = ir.sequence 'g2p.amp.record'.next_by_code()
   │     → AMP-UG-<year>-NNNNN   (generated: cannot be typed or duplicated)
   ├─ INSERT pbms.g2p_amp_record   state = committed
   └─ _check_commitment            commitment > 0
```

Opening a record computes, per read, nothing a person entered:

```
_compute_amounts
├─ amount_assigned     Σ programme.rpcms_amount_assigned     (PBMS entitlements, state=assigned)
├─ amount_delivered    Σ programme.rpcms_amount_delivered    ← Trace H
├─ household_count     Σ programme.rpcms_household_count
└─ usage_note          one line; says so plainly when delivered is still 0
```

**Why the donor is a `Char` and not a `Many2one`:** a dropdown implies a donor
code list in Master Data. OPM has none, and a new donor can appear at any time,
so the name is typed once here and read everywhere else — the programme's
`rpcms_donor_name` is `related` to it and is never typed again.

**One record, several programmes, each with its own share (8 Dec 2026).** The
link lives on the programme (`rpcms_amp_record_id`), and so does the share
(`rpcms_total_amount`, "Amount allocated to this programme", typed). Stored
computes on the record add the shares up:

```
_compute_allocation   (depends on programme_ids.rpcms_total_amount)
├─ programme_count
├─ amount_allocated    Σ programme.rpcms_total_amount
├─ amount_available    commitment − allocated
└─ is_available        amount_available > 0   ← the Funding dropdown's domain
```

`program._check_rpcms_amp_share` refuses a share bigger than what the other
programmes left, naming them; `amp_record._check_commitment` refuses lowering a
commitment below what is allocated. On the programme form
`rpcms_amp_available` shows what would be left, live, as the amount is typed.
Until 8 Dec 2026 one record funded one programme (a UNIQUE index, dropped by
migration `17.0.1.0.2`). The record also refuses to be deleted, closed or put
back to draft while a programme uses it.

## Trace A — Step 1: create a refugee programme

```
Odoo › Programs › New   (target registry = Refugee Household)
└─ addon/models/program.py  G2PProgramDefinition.create(vals_list)
   ├─ super().create  →  INSERT pbms.g2p_program_definition
   │     is_refugee_programme (stored compute) = (target_registry == 'refugee_household')
   ├─ _rpcms_provision()                                   (idempotent)
   │   ├─ g2p.workflow.stage.definition  "OPM approval" × {ENROLMENT, DISBURSEMENT}
   │   ├─ if benefit type AND amount per household:
   │   │   ├─ g2p.benefit.codes            <code>-BEN   (UGX, 0 dp)
   │   │   ├─ g2p.program.benefit.codes    max_quantity = amount per household
   │   │   └─ g2p.entitlement.rule.definition  <code>-ENT  quantity = amount,
   │   │        pbms_domain = [('enrolled_in', '=', '<code>')]
   │   └─ no rules yet ⇒ g2p.refugee.eligibility.rule  household_size > 4  ("Default rule")
   │      else ⇒ _rpcms_sync_rules()
   └─ rpcms_publish_to_master_data()                       ← Trace F
```

**Scope by enrolment** (8 Dec 2026). The scope and entitlement rules say
`enrolled_in`, not `programme_code`: a household may be in several programmes,
so the register row has no single programme to compare with. Migration
`17.0.1.0.3` (`migrations/17.0.1.0.3/post-migrate.py`) rewrites
`'programme_code'` → `'enrolled_in'` in existing rules whose mnemonic ends in
`-SCOPE` or `-ENT`; a rule an officer wrote by hand is left alone.

`write()` re-provisions when benefit type, amount, mnemonic, description or
target registry change, and republishes when any of those **or `program_status`**
change. Constraint `_check_rpcms` validates dates and amounts.

**Two amounts, kept apart:** `rpcms_benefit_amount` (per household — becomes the
entitlement rule) and `rpcms_total_amount` (the budget — RPCMS-only; PBMS has no
field for it; drives *Assigned so far* / *Remaining* / over-budget warning).

**The budget is not typed.** Choosing an AMP record sets `rpcms_total_amount` to
its commitment and makes the field read-only. `_rpcms_amp_total(vals)` does it in
`create` and `write` as well as in the onchange, because a JSON-RPC caller — the
demo seed, a script — never fires an onchange and would otherwise leave the
budget at zero, failing Step 1 with no hint why. Changing the commitment on the
record writes the new budget through to the programme.

## Trace B — Step 5: link a partner (the gate)

```
Programme › Link partner  →  action_rpcms_link_partner  →  _rpcms_require_ready
└─ wizard addon/wizards/link_partner_wizard.py
   ├─ _partner_options: rpcms_db.registry_partners()           SQL → refugee_registry.g2p_register_ngo_partners
   ├─ _compute_overview: shows each partner's validation / MoU / compliance
   └─ action_link()
      ├─ g2p.agency  create-or-update  {name, agency_mnemonic = PRT-…, admin contact}   ← projected FROM the registry
      └─ g2p.agency.program.benefit.codes.create(...)
           └─ addon/models/agency_link.py  create()   ★ THE GATE
                partner_blockers(registry_partners()[ref])     — not VALIDATED / (MoU not SIGNED: only if MOU_REQUIRED) /
                ⇒ UserError if any                                not COMPLIANT / permit expired
                already linked ⇒ UserError
              then  rpcms_publish_to_master_data()   (the partner appears in the household form)
```

The rule is evaluated **live against the registry** at the moment of linking.
`unlink()` republishes too. **Linking is what makes a partner serve** (8 Dec
2026): from that moment it serves the programme's households in its own zone,
with nothing written to the register. **Unlinking is allowed**
(`action_rpcms_unlink`) and says what it leaves behind — the households in that
zone still served by another partner, or a warning that they now have none.

## Trace C — Step 7: an enrolment list (PBMS checks eligibility)

Since 18 Dec 2026 this is PBMS's own screen, as on play.openg2p.org; the addon
only adds the snapshot and the read-back.

```
Programme › Eligibility Rules tab      g2p.eligibility.rule.definition   (PBMS's model)
   rule 1  <code>-SCOPE  NONE       [('enrolled_in','=','<code>')]   made by _rpcms_provision, locked
   rule 2+ (officer's)  INTERSECT / EXCEPT  e.g. [('household_size','>',4)]
           addon/models/pbms_rules.py refuses UNION, a rule numbered 1, or touching rule 1

Enrolment Cycles › Create New Cycle    g2p.enrollment.cycle.create.wizard → g2p.enrollment.cycle
   › View › Create New Version         g2p.beneficiary.list.create({enrollment_cycle_id, list_stage: enrollment})
      addon beneficiary_list.py create()
         rpcms_rules_snapshot = JSON of program._rpcms_rules_snapshot()   (the rules as they were)
      eligibility_process_status = pending
```

──────── asynchronous, ≤ 5 s ────────
refugee-pbms-celery-beat   beneficiary_list_beat_producer
   SELECT pbms.g2p_beneficiary_list WHERE eligibility_process_status = pending
   → processing; send_task(beneficiary_list_worker)
refugee-pbms-celery-worker  beneficiary_list_worker
   ├─ RegistryFactory.get_registry_class("refugee_household")
   │     REGISTRY_ADAPTERS_REFUGEE_HOUSEHOLD_CONNECTOR = db  ⇒ RefugeeHouseholdDB(connection)
   ├─ load the programme's g2p_eligibility_rule_definition rows (pbms)
   ├─ RefugeeHouseholdDB.iter_eligible_ids(rules)
   │     domain.py compiles each pbms_domain → WHERE;  _transport combines with INTERSECT
   │     ('enrolled_in','=',code) → column == value on a hybrid_property whose
   │       comparator emits EXISTS (SELECT 1 FROM g2p_rpcms_programme_enrolments e
   │         WHERE e.internal_record_id = h.internal_record_id
   │           AND e.status = 'ACTIVE' AND e.programme_code = code)
   │     SELECT internal_record_id FROM refugee_registry.g2p_register_refugee_households WHERE …
   ├─ INSERT pbms_bgtask.beneficiary_list_details (registrant_details: [{registrant_id = internal_record_id, …}])
   ├─ summaries → beneficiary_list_summary_household
   └─ UPDATE pbms.g2p_beneficiary_list  eligibility_process_status = complete

──────── back in Odoo, ≤ 1 min (cron) ────────
addon/models/beneficiary_list.py  _cron_rpcms_collect
└─ _rpcms_collect → _rpcms_is_latest (an older list never overwrites a newer one)
   └─ _rpcms_collect_eligibility
        eligible_ids = list_registrants(list_id)                SQL → pbms_bgtask
        serving = program._rpcms_serving_by_zone()              zone → "Name (REF), …"
        for hh in programme_households(code):                   SQL → refugee_registry
            reasons = explain_rule(rule, hh) per snapshot rule  (✓ / ✗ / ? — the rule's own domain, evaluated)
            serving_partners = serving.get(hh's zone)           (Served by; empty = nobody yet)
            eligible = hh.internal_record_id in eligible_ids    ← PBMS's verdict, not ours
            mismatch = eligible != rules combined by set operator  (should never be true; ? never flags)
            UPSERT g2p.refugee.eligibility.result
        rpcms_collected = True
```

**The addon never decides eligibility.** It reads PBMS's verdict and adds an
explanation. A `mismatch = True` row means the explanation and PBMS disagree —
a bug to investigate, not a state to rely on.

## Trace D — Approvals

PBMS's *Approvals* menu → `g2p.beneficiary.list.action_approve_stage(reason)`,
one call per workflow stage (the addon creates one, "OPM approval"). On the last
stage the list is `APPROVED`: an **enrolment** list locks its cycle and becomes
the households disbursement cycles draw from.

A **disbursement** list may be approved too (since 18 Dec 2026; until then the
addon refused it). PBMS then writes `envelope_creation_status = pending`, which
is what its celery beat producer looks for to create a payment envelope and call
G2P Bridge. **The addon's `beneficiary_list.write()` turns that `pending` into
`not_applicable` for refugee disbursement lists**, so no envelope is ever
created — this override is now the code that enforces R1. Its `create()`
refuses a disbursement list on a closed cycle; `disbursement_cycle.create()`
refuses a cycle until the programme has an approved enrolment list.

## Trace E — Steps 8–9: disbursement cycle and entitlements

```
Programme › Entitlement Rules tab      g2p.entitlement.rule.definition   ONE per refugee programme
   quantity   = the amount per household   (rpcms_benefit_amount reads it)
   multiplier = who receives it: empty = per household, or a recipients field
                (locked once aid was distributed — pbms_rules.py)

Disbursement Cycles › Create New Cycle  g2p.disbursement.cycle.create.wizard
   + Cycle end (addon wizard)             → context rpcms_cycle_end → cycle.rpcms_end_date
   cycles of one programme cannot overlap; must sit inside the programme dates
   rpcms_state = draft  ("Awaiting approval")
   › View › Create New Version          g2p.beneficiary.list.create({disbursement_cycle_id, list_stage: disbursement})
──── async ────
beat → worker: takes the approved enrolment list's households, computes each one's entitlement
       from g2p_entitlement_rule_definition → beneficiary_list_details.registrant_details[].entitlement,
       entitlement_process_status = complete
──── cron, ≤ 1 min ────
_rpcms_collect_entitlements
   computed = list_registrants(list_id)        — all complete? else return False and wait
   for each computed household that is ELIGIBLE (checked again here) and amount > 0:
       UPSERT g2p.refugee.entitlement  state = assigned
   households no longer present ⇒ state = superseded          (re-running replaces, never duplicates)
Approvals › approve the list            rpcms_state (computed) = active  ("Open for distribution")
                                        envelope_creation_status forced to not_applicable
Cycle › Distribution                    opens the distribution screen (ours)
Cycle › Close cycle  action_rpcms_close rpcms_closed = True → "Closed"; not while computing
```

**No payment happens.** The approved disbursement list never gets an
envelope (`not_applicable`), and G2P Bridge is unreachable (R1). Entitlements are records.
They are **not** written to the registry's assistance ledger (05 §not wired).

## Trace F — publishing programmes and partners to Master Data

```
program.py  rpcms_publish_to_master_data()        called by: create, write, link, unlink,
                                                  post_init_hook, hourly cron, run.sh pbms_addon
   programmes = refugee programmes with program_status = ACTIVE
   partners   = agencies linked to any of them
   connect(RPCMS_MASTER_DATA_DSN):                  (psycopg2, platform Postgres)
     UPSERT g2p_attributes        RPCMS_PROGRAMME, RPCMS_PARTNER
     DELETE g2p_attribute_values  WHERE attribute_id IN (those two)      ← rebuilt in full
     INSERT one value per programme  value_code = mnemonic, value_id = prg-<mnemonic>
     INSERT one value per partner    value_code = PRT-…,   value_id = prt-<ref>
```

Then the registry's household form dropdowns (`attribute_id = RPCMS_PROGRAMME /
RPCMS_PARTNER`) show the new lists on their next load, via `master-data-api`.

## Trace G — syncing locations from Master Data

```
location.py  rpcms_sync_from_master_data()       hourly cron, post_init_hook, run.sh, "Sync" button
   SELECT master_data.g2p_geo_level_values (+ levels)
   UPSERT g2p.refugee.location {code, name, level, parent_id}
```

This mirror is what `rpcms_target_location_ids` picks from, and what the
**registry** walks (via `REFUGEE_PBMS_DB_DSN`) to decide whether a household is
inside a programme's target area. Master Data stays the authority; if the mirror
is stale, run *Sync* or wait for the hourly cron.

## Trace H — what a programme has actually delivered

```
AMP record (or programme) read
└─ addon/models/program.py  _compute_rpcms_delivered
   └─ read_group on g2p.refugee.distribution   (PBMS's own database)
        domain  program_id IN ids AND distributed = True
        sum(amount) grouped by program_id
```

*Delivered* is what the distribution desk marked as handed over on the
programme's distribution lines (step 10), in every cycle, closed ones included.
Until 17 Dec 2026 this read the registry's shared assistance ledger, which
nothing wrote; the ledger is now retired (DECISIONS C1).

**Assigned ≠ delivered ≠ paid.** *Assigned* is what PBMS decided a household is
entitled to; *delivered* is what a partner **recorded** in the ledger as handed
over. RPCMS makes no payments either way. The two move independently — a partner
can record a handover before PBMS assigns anything — which is why the record's
`usage_note` says each half in its own sentence.

A registry that cannot be reached returns 0 rather than breaking the form, the
same as `_compute_rpcms_households`. Nothing in the demo writes ledger rows, so
*delivered* is 0 on a freshly seeded system; the note on the record says so
rather than leaving a bare zero to interpret.
