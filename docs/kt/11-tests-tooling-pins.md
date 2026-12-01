# 11 — Tests, scripts, version pins and Helm

## 1. Test suites

### 1.1 Registry — `./run.sh test`

Runs **inside `refugee-registry-staff-api:local`** (the only place the platform's
own packages are installed at the right versions), with `refugee-extension/`,
`test/`, `scripts/`, `mocks/`, `docker/`, `helm/` mounted **read-only from disk**
— so it tests your edits without a rebuild. Last run: **274 passed, 6 skipped** (25 Nov 2026).

| File | Tests | Guards |
|---|---|---|
| `refugee-extension/tests/test_platform_contract.py` | 7 | **The by-name contract** (04 §2): every `G2PRegister<M>`, schema, domain service and the id generator exists under the names the platform looks up |
| `…/test_registers.py` | 10 | Register structure: the ledger's duplicate key and NULL guard exist only on the register table (intake/history stay nullable so drafts save); **no ProGres profile column** on households or members; **no payment column** on the ledger; table names; geo columns come from the Master Data mixin |
| `…/test_domain_services.py` | 13 | Partner validation/rejection on ingest, MoU signing rules, member validation (one HEAD, same person twice), `recompute_composition` |
| `…/test_intake_form_fixes.py` | 19 | The generated form metadata: `section-editable` left out, evidence fields read-only, server-owned partner fields stripped, MoU set only by signing, cascading location widget, composition calculated not typed, `VIEW_ONLY` sections on the record but deleted from the form, and **the committed SQL matches the generator** |
| `…/test_geo_derivation.py` | 6 | `GeoDerivationService.flatten` against the Master Data hierarchy shape |
| `…/test_referral_and_idempotency.py` | 11 | Ledger idempotency (`client_event_uuid`) vs the duplicate rule; PRECHECK/RACE referrals |
| `…/test_demo_data_files.py` | 15 | The mock data files are complete and consistent (`PRT-` = last six URSB digits, stated outcome = derived compliance, an inactive ProGres ID and free spares exist); `reset_demo` covers every register table and keeps metadata and policies; the demo programmes are complete and within budget |
| `…/test_connectors_against_mocks.py` | 6 | The real HTTP connectors against the running mocks (**skipped** when the mocks are not reachable — that is most of the 6 skips) |
| `…/test_bulk_import.py` | 39 | The CSV contract **held against the form's own metadata** (every required form field is mappable or assigned later; vocabularies are the form's; no server-owned column), line numbering, grouping, next-step wording, that the staff token reaches `finalize_submission`, and that **the programme section is never submitted** |
| `…/test_assignment.py` | 13 | A household may be registered with neither a partner nor a programme, but not with half of the pair; the approval gate skips an unassigned one; the location filter looks **up as well as down** and refuses a place PBMS does not know; a blocked partner or a missing selection refuses the whole run |
| `refugee-registry/test/test_rp_pin_lockstep.py` | 5 | The registry pin is identical in every Dockerfile and the Helm chart |

### 1.2 PBMS fork — run inside its celery image

Not part of `run.sh`. Verified command (41 passed):

```bash
cd rpcms-pbms
docker run --rm -v "$PWD:/w:ro" -w /w --entrypoint sh refugee-pbms-celery:local \
  -c 'pip install -q pytest pyyaml && python -m pytest test -q -p no:cacheprovider'
```

| File | Guards |
|---|---|
| `test/test_duplicate_rule.py` | `CrossPartnerDuplicateRule` (PBMS's side of the duplicate decision) |
| `test/test_compound_rules.py` | Three or more eligibility rules chain (the upstream `CompoundSelect` bug, 06 §4) |
| `test/test_register_config.py` | Every register is configurable end to end; connection strings decode |
| `test/test_pbms_pin_lockstep.py` | The PBMS pin is identical everywhere |

The fork's GitHub workflow (`.github/workflows/checks.yml`) runs only the last two.

### 1.3 Not automated

The Odoo addon (`g2p_refugee_programme`) and the UI overlay have no automated
tests. They were verified by hand through the browser; the UI build itself is a
TypeScript type check.

## 2. Scripts

### Registry — `refugee-registry/scripts/`

| Script | Run as | What it does |
|---|---|---|
| `generate_register_metadata.py` | `python3 scripts/generate_register_metadata.py` (host) | Writes 8 of the 9 SQL files in `meta_data/register-metadata/` from `SECTIONS`, `TABS`, `FORMS`, `SEARCH`, `TRANSLATIONS`. Then `./run.sh seed` |
| `demo_seed.py` | `./run.sh demo-seed` | **Idempotent, non-destructive.** Partners from `mocks/data/ngo_partners.json` (real URSB/NGO calls); PBMS programmes `PRG-2026-001` (complete through entitlements) and `PRG-2026-002` (ready for eligibility) over Odoo JSON-RPC; households authenticated with ProGres. **Writes register rows directly** — no submission, no AWE request, no history row. Also seeds the **unassigned pool** (`UGA-00500015`–`24`, no partner, no programme) and a second operating partner, `PRT-812045`, linked to `PRG-2026-001` alongside `PRT-412900` |
| `reset_demo.py` | `./run.sh reset-demo` (dry run) / `--yes` / `--orphans` | Removes RPCMS data from the registry, AWE requests, PBMS refugee programmes and everything under them, and their bg-task rows. **Keeps** registers, forms, policies, Master Data, logins. `--orphans` removes only AWE requests whose record is gone. A full reset ends with a **sweep** over every table in the registry DB outside its KEPT list, so a missed table is reported rather than surfacing as stale rows later |
| `bulk_import.py` | `./run.sh import <cmd>` | CSV import CLI (`template`, `fields`, `upload`, `columns`, `list`, `show`, `lines`, `auth`, `submit`, `discard`). Aliases the extension on line one. `submit` warns that it has no staff session |
| `assignment.py` | `./run.sh assign <cmd>` | Assignment CLI (`overview`, `partners`, `locations`, `pool`, `to-partner`, `programmes`, `held`, `to-programme`, `history`). Same service the screens drive. `--all` means *everything the same filters show*, which is why the filter options repeat on the write commands |
| `bump-rp-version.sh` | `scripts/bump-rp-version.sh [-n] <ver>` | Moves the registry pin in every Dockerfile **and** the Helm chart at once; refuses a version not published on both Docker Hub and the Helm index |

`in_registry` / `bulk_import` in `run.sh` run these inside a throwaway
`refugee-registry-staff-api:local` container on the platform network.

### PBMS — `rpcms-pbms/scripts/bump-pbms-version.sh`

Same idea for the PBMS pin.

## 3. Version pins

| Pin | Value | Where | Kept in step by |
|---|---|---|---|
| Registry platform | **`1.2.2-rc.700`** | `refugee-registry/docker/{staff-api,partner-api,celery,db-seed}/Dockerfile` (`ARG RP_VERSION`), `refugee-registry/helm/openg2p-refugee-registry/Chart.yaml` | `test_rp_pin_lockstep.py`, `bump-rp-version.sh` |
| PBMS platform | **`4.0.0-rc.22`** | `rpcms-pbms/docker/{odoo,celery,staff-portal-api}/Dockerfile`, `rpcms-pbms/helm/openg2p-pbms/Chart.yaml` (dependency) | `test_pbms_pin_lockstep.py`, `bump-pbms-version.sh` |
| Reference clones | SHAs | `docs/PINS.md` | by hand |
| Platform services | `awe 1.2.2`, `master-data-api 1.1.3`, `iam 1.4.2`, Keycloak `24.0`, … | the platform gate compose (upstream) | upstream |

Why `rc.700` and not the released `1.2.1`: `docs/PINS.md` §2.

The PBMS fork's chart `version: 0.0.0-develop` is upstream's CI placeholder for
the chart's *own* version (overridden at package time); its dependency is pinned
exactly.

**Changing a pin is a rebuild of every image** and should be followed by
`./run.sh test`, the PBMS tests, and a click-through of the nine steps.

## 4. Helm charts — deployment only

| Chart | Wraps |
|---|---|
| `refugee-registry/helm/openg2p-refugee-registry/` | upstream `openg2p-registry` 1.2.2-rc.700 |
| `rpcms-pbms/helm/openg2p-pbms/` | upstream `openg2p-pbms-platform` 4.0.0-rc.22 (vendored `.tgz` in `charts/`) |

Neither is used locally — the local system is Docker Compose only. They have not
been deployed to a cluster in this project.

## 5. After you change something — what to re-run

| You changed | Do |
|---|---|
| A `.py` file in `refugee-extension/` | `./run.sh test`; rebuild + restart `staff-api` and `celery` (02 §5) |
| A form/section/label | edit `generate_register_metadata.py` → run it → `./run.sh seed` |
| `g2p_register_definitions.sql` | `./run.sh seed`; restart celery too |
| A model column | add it; restart staff-api (migrate adds the column); renames are **not** migrated |
| The PBMS addon | `./run.sh pbms` (rebuilds, recreates stale containers, upgrades the addon) |
| The registry adapter | rebuild `refugee-pbms-celery` and `-staff-api`, recreate them; run the PBMS tests |
| The UI overlay | `./run.sh ui` |
| A mock data file | rebuild `refugee-mocks` and recreate the four mock containers |
| Anything on either side of 08 §3's shared identifiers | re-check the other system |

Also see HANDOVER §9 "If you change something, check these".
