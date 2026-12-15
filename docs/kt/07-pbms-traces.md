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

## Trace C — Step 7: run eligibility

```
Programme › Run eligibility
└─ program.py action_rpcms_run_eligibility()
   ├─ _rpcms_require_ready; households enrolled? (count_programme_households → SQL on the enrolments)
   ├─ at least one enabled rule; no run already pending/processing
   ├─ previous list still PENDING approval ⇒ action_reject_stage("Superseded…")
   ├─ _rpcms_sync_rules()   ── COMPILES the rule builder into PBMS rules:
   │     DELETE g2p.eligibility.rule.definition for the programme
   │     <code>-SCOPE  rule 1  set_operator NONE       [('enrolled_in','=','<code>')]
   │     <code>-R2..   rule n  set_operator INTERSECT  [('household_size','>',4)] …
   ├─ g2p.enrollment.cycle.create(...)           (a locked cycle cannot be re-run, so each run opens one)
   └─ g2p.beneficiary.list.create({enrollment_cycle_id, beneficiary_list_id: uuid,
                                   rpcms_rules_snapshot: JSON of the enabled rules})
         eligibility_process_status = pending
   → notification "Sent to PBMS … press Refresh results"
      (`_notify` in program.py; **not sticky** — Odoo closes it after 4 s and
       freezes that timer while the pointer is over it)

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
   │     (+ CrossPartnerDuplicateRule — skipped, not configured)
   ├─ INSERT pbms_bgtask.beneficiary_list_details (registrant_details: [{registrant_id = internal_record_id, …}])
   ├─ summaries → beneficiary_list_summary_household
   └─ UPDATE pbms.g2p_beneficiary_list  eligibility_process_status = complete

──────── back in Odoo, ≤ 1 min (cron) or on "Refresh results" ────────
addon/models/beneficiary_list.py  _cron_rpcms_collect / action_rpcms_refresh_results
└─ _rpcms_collect → _rpcms_is_latest (an older list never overwrites a newer one)
   └─ _rpcms_collect_eligibility
        eligible_ids = list_registrants(list_id)                SQL → pbms_bgtask
        serving = program._rpcms_serving_by_zone()              zone → "Name (REF), …"
        for hh in programme_households(code):                   SQL → refugee_registry
            reasons = explain(rule, hh) for each snapshot rule  (✓/✗ text per rule)
            serving_partners = serving.get(hh's zone)           (Served by; empty = nobody yet)
            eligible = hh.internal_record_id in eligible_ids    ← PBMS's verdict, not ours
            mismatch = eligible != all(reasons passed)          (should never be true)
            UPSERT g2p.refugee.eligibility.result
        rpcms_collected = True
```

**The addon never decides eligibility.** It reads PBMS's verdict and adds an
explanation. A `mismatch = True` row means the explanation and PBMS disagree —
a bug to investigate, not a state to rely on.

## Trace D — approve eligibility

`action_rpcms_approve_eligibility` → collect once more → `latest.action_approve_stage(...)`
on the **enrolment** list. After this the list is locked and cycles can draw from it.

`beneficiary_list.py` overrides `action_approve_stage` for one purpose: it
**refuses to approve a refugee *disbursement* list** ("RPCMS records entitlements;
it does not disburse"). Approving a disbursement list is what makes PBMS create
an envelope and call G2P Bridge — so this override is the code that enforces R1.
Its `create()` also refuses a disbursement list for a cycle that is not Active.

## Trace E — Steps 8–9: cycle and entitlements

```
Cycles & entitlements › New cycle        g2p.disbursement.cycle.create   rpcms_state = draft
Activate   action_rpcms_activate          only one active cycle per programme
Assign     action_rpcms_assign
   ├─ active? eligible households? not already computing?
   ├─ _rpcms_budget_warning  (assigned + this cycle vs rpcms_total_amount)
   ├─ re-assert <code>-ENT quantity = rpcms_benefit_amount
   └─ g2p.beneficiary.list.create({disbursement_cycle_id, beneficiary_list_id: uuid})
──── async ────
beat → worker: takes the approved enrolment list's households, computes each one's entitlement
       from g2p_entitlement_rule_definition → beneficiary_list_details.registrant_details[].entitlement,
       entitlement_process_status = complete
──── cron / Refresh ────
_rpcms_collect_entitlements
   computed = list_registrants(list_id)        — all complete? else return False and wait
   for each computed household that is ELIGIBLE (checked again here) and amount > 0:
       UPSERT g2p.refugee.entitlement  state = assigned
   households no longer present ⇒ state = superseded          (re-running replaces, never duplicates)
Close      action_rpcms_close             not while computing
```

**No payment happens.** The disbursement list is never approved for
disbursement, and G2P Bridge is unreachable (R1). Entitlements are records.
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
   └─ rpcms_db.programme_delivered(code, benefit_type, starts, ends)   RPCMS_REGISTRY_DSN
      SELECT coalesce(sum(l.value_ugx), 0)
        FROM g2p_register_assistance_ledger l
        JOIN g2p_register_refugee_households h
          ON h.progres_id = l.household_progres_id AND h.record_status = 'ACTIVE'
       WHERE EXISTS (ACTIVE enrolment of h in code) AND l.record_status = 'ACTIVE'
         AND l.assistance_type = benefit_type
         AND (l.handover_at IS NULL OR l.handover_at::date BETWEEN starts AND ends)
```

The shared ledger is the **national** record of assistance and carries no
programme code, so a row is attributed through the household it names. Since
8 Dec 2026 a household may be in several programmes, so the household alone no
longer says which one a delivery belongs to: a row counts for a programme when
the household is enrolled in it, the row's assistance type is the programme's
benefit type, and it was handed over within the programme's dates. A household
cannot be in two programmes of one benefit type whose dates overlap (the
enrolment rule, 05 Trace G), so no delivery is counted for two programmes.
`household_progres_id` is the same identifier as the household's `progres_id` —
the ledger is keyed on it precisely so the duplicate rule works across partners
without joining to any one partner's data (04, C1).

**Assigned ≠ delivered ≠ paid.** *Assigned* is what PBMS decided a household is
entitled to; *delivered* is what a partner **recorded** in the ledger as handed
over. RPCMS makes no payments either way. The two move independently — a partner
can record a handover before PBMS assigns anything — which is why the record's
`usage_note` says each half in its own sentence.

A registry that cannot be reached returns 0 rather than breaking the form, the
same as `_compute_rpcms_households`. Nothing in the demo writes ledger rows, so
*delivered* is 0 on a freshly seeded system; the note on the record says so
rather than leaving a bare zero to interpret.
