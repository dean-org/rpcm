# RPCMS deployment on OpenG2P

Use an existing Kubernetes namespace with [OpenG2P Commons](https://github.com/OpenG2P/commons). The release script uses the [published Helm repository](https://github.com/OpenG2P/openg2p-helm) and this repository's Registry and PBMS extensions. Start in UAT with fictional data. The versions include release candidates.

| Helm release | Contents |
|---|---|
| refugee-registry | Registry 1.2.2-rc.700, staff UI, APIs, database seed, Celery worker and Beat |
| pbms | PBMS 4.0.0-rc.22, Odoo, staff API and background jobs |
| connector | Native Registry Connector 1.0.0, internal API, worker and Beat |
| rpcms-reporting | Optional RPCMS chart for Apache Superset 6.1.0 |

## 1. Prepare the environment

- Provision Commons separately. Confirm PostgreSQL, Redis, MinIO, Keycloak staff realm, IAM, Staff Portal, Master Data with settlements, AWE, Partner Management, consent and notification services. Check the namespace's Istio gateways, TLS trust, DNS, persistent storage, backup and image pull access. The connector expects `commons-postgresql` and `commons-redis-master` by default. Provision ODK Central separately with trusted HTTPS.
- Route the zone's `registry`, `staff-registry`, `partner-registry`, `pbms`, `pbms-bg-task`, `idgenerator-refugee-registry` and `superset` hosts. Check the Commons hosts in [registry.yaml](registry.yaml). Use approved integration URLs and credentials for ProGres, URSB, NGO Bureau, UGPass, AMP and NIMES. The configured DNS names alone do not provide those integrations.
- Put environment-specific Helm overrides in ignored files under `deploy/site/` named `refugee-registry.yaml`, `pbms.yaml`, `connector.yaml` and `rpcms-reporting.yaml`. Keep these in deployment configuration management. Review resource limits, upstream image pins, pull secrets, network policies and gateway names. The reporting gateway defaults to `internal`. Keep connector management restricted to operators.
- Use the site's secret manager to provision the Kubernetes Secret `rpcms-connections` in this namespace. Its `registry-dsn` is the Registry PostgreSQL connection for the PBMS household adapter. Its `pbms-dsn` is the PBMS PostgreSQL connection for Registry. Use separate least-privilege database logins and a URL such as `postgresql://USER:PASSWORD@HOST:5432/DB?sslmode=verify-full` with encoded credentials and a trusted CA. Verify database names and grants against the site. Never commit secrets or pass passwords in Helm values.

## 2. Check and build

Run from the repo root on a Linux builder with Git, Bash, Docker, Helm, Python 3 with PyYAML, kubectl and PostgreSQL client tools. Replace example values. Use a clean, committed revision and a unique tag per build.

```bash
bash setup.sh
export RPCMS_DOMAIN=uat.example.org
export RPCMS_NAMESPACE=rpcms
export RPCMS_REPOSITORY=images.example.org/team
export RPCMS_TAG="$(git rev-parse --short=12 HEAD)-uat1"
export RPCMS_AWE_REVIEWER=rpcms-reviewer
bash deploy/release.sh check
bash deploy/release.sh build
```

Use an actual AWE user ID for the reviewer before building. The seed image embeds this non-secret ID. New policies forbid self-approval. Existing policies keep their current rules, even if they previously allowed self-approval. Review and version those policies in AWE before enabling intake.

The check downloads dependencies, lints and inspects rendered manifests without installing them. The build prints nine image references. Have CI scan and publish all nine to the configured repository, then confirm the cluster can pull them. The script never pushes images. Use the same environment values for installation.

## 3. Deploy the core services

Back up databases and object storage first. Verify the context and namespace before installing.

```bash
export RPCMS_CONTEXT=your-uat-context
kubectl --context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE" get pods
bash deploy/release.sh apply
helm list --kube-context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE"
kubectl --context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE" get pods,jobs
```

1. Check the database jobs and the Registry staff client's service-account permissions for AWE. Verify the callback URL `https://staff-registry.DOMAIN/awe/webhooks/decision` and shared callback secret. Assign submitter and reviewer access in IAM. Check the four intake and change-request policies in AWE.
2. In PBMS Apps install or upgrade `pbms_theme_extension`, `g2p_registry_type_addon`, `g2p_registry_addon`, `g2p_beneficiary_authentication` and `g2p_refugee_programme`. Verify the refugee household register and test household lookup.
3. Configure hosted application links and matching client roles in IAM and Staff Portal. Test access with a regular staff account. Local Compose users, local URLs and local ODK setup scripts are development-only.

## 4. Connect one ODK project

1. Publish [the XLSForm](../refugee-registry/poc/pmt/rpcms-pmt-survey.xlsx) in Central. Give a dedicated Central account Project Viewer access. Record the numeric project ID and published form ID.
2. Check Registry **Ingest Configurations → Templates** for `ODK_PMT_UPDATE` and `RefugeeHousehold`. If absent, upload [the mapping](../refugee-registry/poc/pmt/odk-household-update.json.j2) with the authenticated Registry Staff API, `POST /documents/upload_documents`, multipart fields `bucket=templates` and `documents` containing the file. Copy `response_body.response_payload.documents[0].document_id`. Use a libpq service configured for Registry administration in `~/.pg_service.conf`.

```bash
export RPCMS_REGISTRY_SERVICE=registry-uat
export DOCUMENT_ID=replace-with-uploaded-document-id
PGSERVICE="$RPCMS_REGISTRY_SERVICE" psql -X -v ON_ERROR_STOP=1 \
  -v template_document_id="$DOCUMENT_ID" -f refugee-registry/seed/odk_pmt.sql
kubectl --context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE" port-forward svc/connector-registry-connector-api 8050:80
```

3. Onboard an approved sender in Partner Management. Check the site's consent and signature requirements. Connector 1.0.0 has outbound JWT signing off by default and its body contains a placeholder signature. Registering a sender alone does not prove authenticity. Verify the deployed signing and verification contract with positive and negative tests before accepting real data. Keep validation enabled. If a signed envelope is required and the connector cannot supply it, block production ingestion pending a compatible integration.
4. Open [connector Swagger](http://localhost:8050/docs) through the tunnel. Check `GET /connectors` first. For a new project/form pair use `POST /connectors`. Replace the example IDs, sender and viewer credentials in a private session. The two JSON fields are strings.

```json
{
  "name": "RPCM PMT Survey",
  "platform": "odk",
  "transport_type": "odk_central",
  "auth_type": "odk_session",
  "data_model_mnemonic": "ODK_PMT_UPDATE",
  "g2p_sender_id": "approved-partner-id",
  "g2p_register_mnemonic": "RefugeeHousehold",
  "source_config_json": "{\"base_url\":\"https://odk.uat.example.org\",\"project_id\":2,\"form_id\":\"rpcms_pmt_poc\",\"poll_interval_seconds\":60}",
  "auth_secret_json": "{\"email\":\"viewer@example.org\",\"password\":\"REPLACE\"}"
}
```

## 5. Install reporting

Create a dedicated PostgreSQL metadata database for Superset and a read-only login named `rpcms_reporting` on Registry and PBMS. Provide Secret `rpcms-reporting` with these keys.

| Key | Value |
|---|---|
| RPCMS_SUPERSET_SECRET | Persistent random encryption key. Back up separately with the metadata database. |
| RPCMS_SUPERSET_ADMIN_PASSWORD | Initial password for Superset user `admin`. Rotate through Superset after setup. |
| RPCMS_SUPERSET_METADATA_URI | Writable Superset metadata database |
| RPCMS_REGISTRY_REPORTING_URI | Registry reporting login |
| RPCMS_PBMS_REPORTING_URI | PBMS reporting login |

Use `postgresql+psycopg2://USER:PASSWORD@HOST:5432/DB` with the site's TLS settings for all three URIs. Configure libpq services for reading Master Data and creating views and grants in Registry and PBMS. Run after the Odoo modules are installed.

```bash
export RPCMS_MASTER_SERVICE=master-uat
export RPCMS_REGISTRY_SERVICE=registry-uat
export RPCMS_PBMS_SERVICE=pbms-uat
bash deploy/reporting-views.sh
bash deploy/release.sh reporting
```

Rerun the views step when settlement names change. Superset initializes the managed dashboard on pod startup. Save custom chart and layout changes in a separate dashboard to preserve them through upgrades.

## 6. Acceptance and recovery

- Register a fictional household, approve it as a different user and confirm a submitter cannot self-approve. Use its Registry **Household ID** in the survey field `household_progres_id`.
- Submit Baseline. Watch the connector worker with `kubectl --context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE" logs -f deployment/connector-registry-connector-worker`. Check `GET /runs` for the submission UUID and Registry correlation ID. Success indicates receipt. Confirm the change request appears, reaches the intended reviewer and updates the household after approval.
- Verify **Computation Scores → PMT_POC_V1**. Repeat with changed answers for Midline and Endline on the same ID. Check all three rounds in `https://superset.DOMAIN/superset/dashboard/rpcms-national-dashboard/`. Validate the scoring weights with programme owners before using results for eligibility.
- Check PBMS household lookup, programme setup and a test entitlement. Confirm unauthorized users cannot access administrative services.
- Each Helm release upgrades separately. On failure stop the rollout, inspect failed jobs and pod logs, and check `helm history RELEASE --kube-context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE"`. Roll back affected releases in reverse order using `helm rollback RELEASE REVISION --kube-context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE" --wait` after assessing schema compatibility. Helm does not undo database migrations, policy changes or uploads. Use tested backups if data restoration is required.
