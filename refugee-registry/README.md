# Refugee Registry

An installable **Refugee Registry** built as a thin extension of the OpenG2P
[registry platform](https://github.com/OpenG2P/registry-platform), modelled on
`farmer-registry` and `crop-registry`.

Built for Uganda's Office of the Prime Minister, Department of Refugees, to
coordinate the NGO partners working in a refugee settlement and to stop the
same household receiving the same assistance twice from different partners.

```
NGO partner  --verified-->  URSB + NGO Bureau      (external, mocked)
     |
     +--MoU signed-->       UGPass                 (external, mocked)
     |
     v
Refugee household --authenticated--> ProGres v4    (external, mocked)
                                      Yes/No ONLY
```

The shared assistance ledger was retired on 17 Dec 2026 (docs/DECISIONS.md C1):
one partner serves a zone, and PBMS refuses a second share to one person in one
cycle. Its tables are kept, dormant.

## The three rules this registry enforces

1. **It records assistance. It never pays.** PBMS computes entitlements and RPCMS records
   them; no disbursement list is ever approved and G2P Bridge is not deployed.
2. **ProGres v4 is authentication only** — a Yes/No, a reference and a time.
   No name, photograph, date of birth or case history is ever stored, because
   refugees have not consented to their ProGres data being shared.
3. ~~One shared ledger across every partner~~ — retired 17 Dec 2026 (see above).

## Registers

| Register | Kind | Purpose |
|---|---|---|
| `NGOPartner` | REGISTER | Organisation, URSB registration, NGO Bureau permit + expiry, operating areas, compliance status, MoU status |
| `RefugeeHousehold` | REGISTER | The household assistance is recorded against. The ProGres ID is an **identifier only** |
| `HouseholdMember` | TABLE | Members listed by the registering partner (client request; **fictional data only** until consent is settled) |
| `SelfRelianceSurvey` | TABLE | Survey rounds (index is an illustrative placeholder) |
| `IdRenewalRequest` | TABLE | ID expiry flags and appointments; renewal happens in ProGres v4 |

## Layout

| Path | Purpose |
|---|---|
| `refugee-extension/` | The refugee domain package: registers, connector interfaces, duplicate-check and referral services, seed metadata |
| `../rpcms-pbms/odoo/g2p_refugee_programme/` | **PBMS addon** for refugee programmes: targeting, rule builder, partner gate, cycles, results (lives in our PBMS fork) |
| `docker-compose.pbms.yaml` | The real OpenG2P PBMS 4.0.0-rc.22 with the refugee register (images from `../rpcms-pbms`) |
| `seed/master_data.sql` | Locations (Region › District › Settlement › Zone) and code lists, idempotent |
| `docs/DEMO_GUIDE.md` | **Running, ports, databases, the 9-step flow, demo script, mocked vs real** |
| `docker/` | Thin Dockerfiles (`FROM openg2p/openg2p-registry-*` + `pip install refugee-extension`) |
| `helm/openg2p-refugee-registry/` | Wrapper chart: pins `openg2p-registry`, supplies the values overlay |
| `mocks/` | The four mocked external systems, as small FastAPI services: ProGres v4, URSB, NGO Bureau, UGPass |
| `scripts/` | `bump-rp-version.sh` (moves the platform pin everywhere at once), `generate_register_metadata.py` |
| `test/` | Guard that the platform pin is identical in every Dockerfile and the chart |

## Local ODK and PMT demo

After the repository's one-time `./setup.sh`, run `./run.sh` from this
directory to start Registry, PBMS, ODK Central and the official OpenG2P Registry
Connector. The command prints the PMT survey URL and the local ODK login file.
See the [ODK and PMT demo guide](poc/pmt/README.md) for the steps to submit,
approve and score a test survey.

## The flow, end to end

```
 fill the form  ->  save          ProGres / URSB / NGO Bureau are called HERE.
                                  An unknown or inactive refugee ID is REJECTED;
                                  a partner that fails is saved NON_COMPLIANT.
                ->  finalize      the submission is routed to an approval policy
                ->  approve       OPM accepts it
                ->  (background)  celery-beat enqueues the ingest, the worker
                                  writes the row into the register
```

A record only reaches the register after approval. Until then it is a
submission, which is the point: a registry should not hold unverified records.

The background step matters. **celery-beat** is what enqueues the ingest — with
a worker but no beat, an approved submission sits at
`register_ingest_process_status = PENDING` for ever.

Functional references are assigned by this extension, not by the platform's
id-generator service (which has only `individual` and `household` id types
configured and answers 404 for ours):

| Register | Reference | Example |
|---|---|---|
| RefugeeHousehold | the ProGres ID itself | `UGA-00423318` |
| NGOPartner | `PRT-` + URSB digits | `PRT-318742` |

## Programmes, eligibility, cycles and entitlements — the real PBMS

Each step happens in the system that owns it, on that system's own screens:

| Step | Where |
|---|---|
| 1 Create programme | PBMS › Programs (addon `g2p_refugee_programme`) |
| 2 Register NGO partner | Registry :3000, NGO intake form |
| 3 Validate NGO | Registry :3000, approve the intake submission |
| 4 Sign MoU (demo) | Registry :3000, MoU section › Sign MoU (demo), approve the change |
| 5 Link partner | PBMS › Programs › Link partner |
| 6 Register households | Registry :3000, household intake form (programme, partner, members) |
| 7 Run eligibility | PBMS › Programs › Run eligibility, Approve eligibility |
| 8 Create cycle | PBMS › Programs › Cycles & entitlements |
| 9 Assign entitlements | PBMS › Programs › Cycles & entitlements › Assign entitlements |

PBMS evaluates eligibility and computes entitlements itself, reading this registry's
households through its `refugee_household` adapter. The registry checks, when a
household is saved, that its partner is linked to the programme in PBMS.
See **[docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md)** for the full flow and a demo script.

## Run it locally

```bash
./run.sh            # platform, Master Data, registry, real PBMS + RPCMS addon, mocks
./run.sh demo-seed  # demo dataset (idempotent, never overwrites existing records)
./run.sh superset   # start the local reporting dashboard by itself
```

| URL | What |
|---|---|
| http://localhost:18116/en | Staff Portal — opens the local RPCMS applications |
| http://localhost:3000 | Registry UI — log in `admin` / `admin` |
| http://localhost:8069/web | **PBMS** (Odoo) — `admin` / `admin`; programmes under **Programs** |
| http://localhost:18082/docs | Registry staff API |
| http://localhost:18070/docs | PBMS staff API |
| http://localhost:18101-18104/docs | The four mocks |

`./run.sh stop` stops everything. `./run.sh status` lists the URLs. All targets and
ports are in [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md).

## Staff Portal

Open the local [Staff Portal](http://localhost:18116/en) and sign in as the
Registry admin. Click a tile to open Identity & Access Management, Registry,
PBMS, ODK Central, AWE, Superset, or the Registry Connector. The services use
their own access controls. For tile or role changes, sign out and sign in again
so the portal gets a fresh token.

`bash run.sh` starts the portal, IAM Admin UI and Superset with the rest of
the stack. On an already running stack, `bash run.sh portal` starts the
portal and IAM Admin UI, and `bash run.sh superset` starts Superset separately.

## AWE Admin UI

`bash run.sh` starts the official OpenG2P AWE Admin UI. On an already running
Registry stack, use `bash run.sh awe` to start the UI by itself.

Open [AWE Policies](http://localhost:18115/policies) and sign in as the local
Registry admin. To change the household approver, open
`registry.change_request.refugeehousehold`, create a draft version, update the
approver in **OPM review**, then activate that version. New requests use the
active version. The UI uses the same local Keycloak hostname as Registry.

## Superset reporting demo

Run `./run.sh superset` after starting Registry and PBMS. The first run pulls
Apache Superset and creates its local metadata database. Sign in as `admin`
using `RPCMS_SUPERSET_ADMIN_PASSWORD` in the credentials file printed by the
setup command. Open the [RPCMS National Dashboard](http://localhost:8088/superset/dashboard/rpcms-national-dashboard/).

- **Registry overview** shows active households, active partners with compliant
  and validated registrations, households with a survey date, and pending change requests from the demo ODK PMT connector.
- **Average PMT by settlement** compares Baseline, Midline and Endline.
- **Overall Average PMT Score** shows surveyed and scored household counts and the
  average of scores linked to the latest approved survey per household and round.
- **PMT scores by settlement** shows the active household count and average PMT
  for each round. A dash means no linked score is available. Run `./run.sh superset` to refresh
  settlement names after Master Data changes.

For a demo, submit a survey for an existing test household, approve the change
request, and refresh the dashboard after score computation. The dashboard
queries aggregate PostgreSQL views through a read-only account. It uses all
current local records. Cash-for-food target coverage, duplicate aid avoided,
longitudinal outcome comparisons, and live AMP and NIMES submissions from the
mockup and fit-gap are outside this first version.

Superset binds to localhost. Its dashboard and account settings persist across
`./run.sh stop` and `./run.sh superset`. The local instance uses SQLite for
Superset metadata and separate PostgreSQL databases for reporting.

## Deploy

Use the [Kubernetes deployment guide](../deploy/README.md) for the OpenG2P
Commons prerequisites, image build, Helm checks, provisioning and smoke tests.

## External systems — MOCK except PBMS

PBMS is the real OpenG2P PBMS. ProGres v4, URSB, NGO Bureau and UGPass each sit behind an abstract interface
in `refugee-extension/.../connectors/base.py`, with one HTTP implementation
serving both the mock and a real endpoint. Swapping in a real system is
configuration, not code:

```
REFUGEE_PROGRES_CONNECTOR=http
REFUGEE_PROGRES_BASE_URL=https://progres-gateway.example.org
```

Each mock can be made to fail on demand (`error`, `timeout`, `slow`) so the
demo can show what happens when ProGres is down on distribution day.

### Which IDs to use

`mocks/data/progres_individuals.json` is the single source of truth for what
the mocks recognise, and it says what each ID is *for*:

| ProGres ID | Authenticates | Use it to show |
|---|---|---|
| `UGA-00423318` | YES | Mary Poni, household of 5; ID expiring, drives the renewal reminder |
| `UGA-00419907` | YES | Already served in March by another partner — the duplicate block |
| `UGA-00431145` | YES | A clean record, straightforward handover |
| `UGA-00402277` | **NO** | An inactive ProGres record — a refused authentication |
| `UGA-00447781` | YES | ID expiring within 60 days |
| `UGA-00455012` | YES | A large household, long-dated ID |

Anything not listed authenticates as **NO**. The live list is also served at
http://localhost:18101/__mock__/known-ids

Partners the compliance mocks recognise: `80020003318742` (Nile Hope, passes),
`80020004412900` (West Nile Relief, passes) and `80020009988001` (Yumbe
Livelihoods Trust, **fails both checks** — use it to show a rejected partner).

**All demo data is fictional.** No real refugee, NGO, registration or permit.
