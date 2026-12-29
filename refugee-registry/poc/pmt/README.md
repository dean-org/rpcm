# Native Gen 2 Registry PMT

Registry 1.2.2-rc.700 uses approved household survey answers to calculate PMT. OpenG2P Registry Connector 1.0.0 polls ODK Central and sends new submissions to the Gen 2 Partner API. [Registry Connector documentation](https://github.com/OpenG2P/registry-connector/blob/1.0.0/api/README.md)

## Run the local demo

Run `./run.sh` from `refugee-registry` to start Registry, PBMS, ODK Central
and the official Registry Connector together. The first start downloads and
builds the pinned ODK Central release, publishes the PMT form, and sets up
the connector, Registry mapping, and PMT score definition. The terminal
prints the survey URL for the project it configured.

Use `./run.sh odk` to start just the ODK components against a running Registry.
Use `./run.sh stop` to stop the stack and keep the data. On a new machine,
run `./run.sh demo-seed` once or register a fictional household before testing.

### Compare survey rounds in Superset

Run `bash run.sh odk` and `bash run.sh superset` from `refugee-registry`. Existing published forms are preserved. For an older form, review any existing draft first, then upload `poc/pmt/rpcms-pmt-survey.xlsx` (version 2026122301) as a new version of the same form in Central and publish it.

Repeat the steps below for Baseline, Midline and Endline using the same household ID and the appropriate survey date. Refresh **RPCMS National Dashboard** after each score completes. Each round counts the latest approved submission per active household. Only PMT scores linked to those approvals contribute to the average. An unchanged submission can lack a new score. N/A means no linked scores. Historical Follow-up submissions remain stored and are excluded from the comparison. The households included may differ across rounds.

1. Open the survey URL printed by `run.sh`, sign in with `rpcms-admin@example.test` and the password in `~/.local/share/rpcms-odk-central-admin.txt`. The local HTTPS certificate is self-signed. Choose **New Submission**.
2. Open an existing test household in Registry. Copy its **Household ID** from **Identity** into **Registry household reference** in ODK. For newly registered households this looks like `HH-2026-000001`. An existing household can still have a reference such as `RPCMS-PMT-DEMO-003`. Choose **Baseline**, set the survey date, and answer **Assistance only**, **No** for an income source, **2** children in school, and **Yes** for savings group membership. Submit and confirm that the row is saved in Central.
3. After the next poll, the worker log shows **Registry accepted payload** with a correlation ID. Allow about a minute for the Gen 2 background jobs. Refresh the same household in Registry, open its **Change Request** card, and review the pending update under **New & Old Values**.
4. In **Approvals**, click **Approve**. Refresh the household after score computation. **PMT Survey Inputs** shows the approved answers and **Computation Scores** shows `PMT_POC_V1 = 60` (40 + 30 − 10 + 0).

To repeat the demo on the same household, change at least one of the four contributing answers so Registry queues a fresh score on approval.

Central keeps submissions in its own PostgreSQL database. The official connector uses a Central project viewer and reads the OData submissions feed. For the local demo, Celery Beat checks for due connectors every 5 seconds and the PMT connector polls Central about every 10–15 seconds under normal conditions. The local Connector API is available at [localhost:8050/docs](http://localhost:8050/docs). Use **GET /connectors** to see the latest poll result or **GET /runs** to see the submission and Registry correlation ID.

The local setup keeps credentials under `~/.local/share` (or
`$XDG_DATA_HOME`). The connector uses dedicated Redis on loopback port 16379.
After a Docker restart, run `./run.sh odk` with Registry running. Setup checks
for a successful scheduled poll at the default demo interval. Zero fetched
means the poll succeeded and there were no new submissions. PostgreSQL keeps the connector's configuration and
poll position across restarts. The [XLSForm](rpcms-pmt-survey.xlsx) defines the
survey questions.

The existing Refugee Household approval policy assigns the demo task to `admin`. Sign in with that account and refresh the change request if the worker has just created it. The Registry worker starts the approval workflow after ingest, including for pending PMT requests that were imported before the workflow was enabled.

## Registry mapping

In Registry, open **Registers → RefugeeHousehold → Score Definition** and select `PMT_POC_V1`. The setup seeds the four attributes below. The worker reads the lookup values and weights from Registry metadata. The staff API exposes the latest result at `POST /register-data/get_scores` and past results at `POST /register-data/get_score_history`.

| ODK field | Registry score input | Points |
|---|---|---|
| `main_food_source` | Choice code | Assistance only = 40, own production plus assistance = 20, market purchases from income = 0 |
| `has_income_source` | Boolean | No = 30, yes = 0 |
| `children_in_school` | Integer from 0 to 20 | −5 per child |
| `savings_group_member` | Boolean | No = 10, yes = 0 |

All four answers are required. For a lookup attribute, **Computation value** maps each answer code to points and **Attribute Weightage** multiplies those points. For example, assistance only gives 40 points with weight `1` and 80 points with weight `2`. Children in school uses the answer itself multiplied by `-5`. The score adds the four contributions. A lower score means lower vulnerability in this sample. Changes to the formula require a new score type to keep historical scores comparable.

## Native Gen 2 update for an existing household

Open the household's **PMT Survey Inputs** section to enter the survey date and
four answers as a Registry change request. After approval, Gen 2 queues the
score when a contributing answer changes. **Computation Scores** displays the
latest computed value.

The connector reads Central's OData feed and posts each new submission to
`POST /partner/ingest_data?data_model=ODK_PMT_UPDATE`.
The Registry data model tells Gen 2 how to interpret the incoming JSON and which
mapping to apply. Ingestion is the backend process that validates and transforms
that submission before creating the change request. The configured data model
reads these paths from the Partner API envelope.

| Purpose | Registry configuration |
|---|---|
| Submission ID | `$.body.header.message_id` |
| Partner and signature | `$.body.header.sender_id` and `$.body.header.signature` |
| Partner payload | `$.body.message.payload` |
| Target household identifier | `$.body.message.payload.household_progres_id`, matched against the **Household ID** (`functional_record_id`) |
| Target section | `refugee_household_pmt_section` when `$.body.message.payload.survey_round` is `BASELINE`, `MIDLINE` or `ENDLINE` |
| Transformation | [odk-household-update.json.j2](odk-household-update.json.j2), with JSON-LD expansion disabled and `OdkPmtSurveyEnricher` as the payload enricher |

The published ODK form keeps the XML field name `household_progres_id` so
existing form installations and the connector mapping can keep using it. Enter
the **Household ID** shown in Registry. The head's **ProGres ID** is a separate
field on newly registered households.

The connector leaves the optional `register_id` and `intake_form_id` parameters
unset so Gen 2 matches the existing household. **Import File** supplies both
parameters and routes CSV rows to intake. The connector tracks its poll position
and uses Central's submission ID to avoid duplicates. Registry
retains the incoming survey in its ingestion records, the approved inputs on
the household and the approved changes in its history.
