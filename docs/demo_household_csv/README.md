# Sample household files for the CSV import

All people and IDs here are **fictional**. Each person has their own ProGres ID,
and the mock ProGres (`refugee-registry/mocks/data/progres_individuals.json`)
answers YES for every one of them. Every location is a **zone**: the full
four-level address (region › district › settlement › zone). The column names
match the import's fields, so the column-matching step fills itself in.

**The `household_id` column is a temporary label**: `HH-1`, `HH-2`, … numbered
within each file, the same on every line of one household. It only tells the
import which lines belong together and is never stored. When a household is
registered, RPCMS issues its real ID, `HH-<year>-<number>`. Your own files can
use any short label (letters, digits, `-` `_` `.` `/`). Putting one member's
ProGres ID there, the old way, also still works.

Upload one at :3000 › *Import* › *Upload a CSV*. Each file can be imported
**once**. After that its people are registered, and importing it again shows the
duplicate refusal.

## The ready-to-use batches

Each file is clean: every household should authenticate and register.

| File | Households | People | Where | IDs | Programme it fits (demo seed) |
|---|---|---|---|---|---|
| `batch_bidibidi_zones.csv` | 10 | 41 | Bidibidi Zones 1–5 | `UGA-00700001`–`041` | PRG-2026-001. Zone 1 is served by PRT-412900 and Zone 5 by PRT-812045 (one partner per zone); the other zones have no partner until one is linked (Nile Hope works in Zone 2) |
| `batch_adjumani_pagirinya_nyumanzi.csv` | 8 | 34 | Pagirinya Blocks A–B, Nyumanzi Blocks A–C | `UGA-00700042`–`075` | PRG-2026-002. No partner yet; Kiryandongo serves Pagirinya Block A once it is registered and linked |
| `batch_koboko_lobule.csv` | 6 | 23 | Lobule Zones 1–2 | `UGA-00700076`–`098` | none seeded. Create a programme targeting Koboko or Lobule |
| `batch_nakivale.csv` | 7 | 18 | Nakivale Base Camp, Juru, Rubondo | `UGA-00700099`–`116` | none seeded (South Western) |
| `batch_kyaka.csv` | 6 | 28 | Kyaka II Zones 1–2 | `UGA-00700117`–`144` | none seeded (South Western) |

The households vary on purpose:

* couples with children;
* single parents;
* elderly couples, some caring for a young relative;
* a parent living with the family;
* people living alone.

So the eligibility rule (*household size > 4* by default) splits each batch.

## The file that fails on purpose

`batch_with_errors_on_purpose.csv` has 7 households, one per outcome:

| Household (head) | What happens | Where |
|---|---|---|
| Rose Kiden `UGA-00700145` | goes through | — |
| Simon Lemi `UGA-00700147` | **INVALID**: the address stops at the settlement (`UG-WN-YUM-BDB`) | reference check, before ProGres |
| Joy Achan `UGA-00700149` | **INVALID**: the address stops at the region (`UG-WN`) | reference check |
| Martin Modi `UGA-00700150` | **INVALID**: no location at all | column check |
| Henry Kose `UGA-00402277` | **refused**: the head is inactive in ProGres, which answers NO | ProGres step |
| Alice Mogga `UGA-00700152` | goes through without Samuel, who has no ID. His line says he was left out | column check |
| Agnes Yangi `UGA-00500003` | **refused as a duplicate**: already registered by `./run.sh demo-seed` | reference check |

## The older files

Their people use IDs `UGA-00600001`–`039`. Since 10 Dec 2026 they use `HH-1`,
`HH-2`, … in the household column like the batches; nothing else changed.

* `data.csv`: two households, and a child with no ID (left out, and the line
  says so).
* `refugee_household_1.csv`: the Smith household (`UGA-00600008`) is recorded
  only as `UG-WN` (West Nile). Since 8 Dec 2026 it is marked INVALID, because
  that is not a full address.
* `refugee_houshold_2.csv`: one household.

## Regenerating

The batch files and their mock IDs were produced by a one-off script, with a
fixed seed. Edit the CSVs freely, but keep every ID listed in
`progres_individuals.json`, or ProGres will answer NO. After changing that file,
`./run.sh` rebuilds the mock (`refugee-mocks:local`).
