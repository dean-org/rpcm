"""Start and provision the local PMT demo using official ODK and OpenG2P services."""

import argparse
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


REGISTRY = Path(__file__).resolve().parents[1]
PMT = REGISTRY / "poc/pmt"
STATE = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
CENTRAL = STATE / "rpcms-odk-central"
CONNECTOR = STATE / "rpcms-native-connector"
ODK_URL = "https://localhost:18443"
CONNECTOR_URL = "http://127.0.0.1:8050"
TOKEN_URL = "http://127.0.0.1:18080/realms/staff/protocol/openid-connect/token"
FORM = "rpcms_pmt_poc"
PROJECT = "RPCM PMT Demo"
SENDER = "rpcms-odk-pmt-test"
DEMO_POLL_SECONDS = 10
# Connector 1.0.0 hardcodes its Beat tick at 60 seconds. Override the
# schedule of the existing native task while keeping the connector's worker.
WORKER_BOOTSTRAP = """
from openg2p_connector_service.worker import celery_app

celery_app.conf.beat_schedule["poll-all-connectors"]["schedule"] = 5
celery_app.worker_main([
    "worker", "--beat", "--loglevel=info", "--concurrency=1",
    "--schedule=/tmp/rpcms-native-connector-beat",
])
"""
IMAGE = "openg2p/registry-connector-api:1.0.0"
BROKER = "rpcms-native-connector-redis"
CONTAINERS = ("rpcms-native-connector-api", "rpcms-native-connector-worker")
CENTRAL_COMPOSE = ("docker", "compose", "--project-directory", str(CENTRAL), "-p", "rpcms-odk-central")


def command(*args, input_text=None, capture=False):
    return subprocess.run(args, input=input_text, text=True, check=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def inspect(name):
    result = subprocess.run(("docker", "inspect", name), capture_output=True, text=True)
    if result.returncode == 0:
        return json.loads(result.stdout)[0]
    if "no such" not in result.stderr.lower():  # Docker 29 prints it lowercase
        result.check_returncode()
    return None


def request(url, method="GET", *, data=None, payload=None, token=None, headers=None,
            tls=None, missing=(), timeout=30):
    headers = dict(headers or {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urlopen(Request(url, method=method, data=data, headers=headers),
                     context=tls, timeout=timeout) as result:
            raw = result.read()
            return json.loads(raw) if "json" in result.headers.get("Content-Type", "") else raw
    except HTTPError as error:
        if error.code in missing:
            return None
        raise RuntimeError(f"{method} {url} returned HTTP {error.code}") from None


def wait_for(url, **kwargs):
    for _ in range(60):
        try:
            return request(url, timeout=3, **kwargs)
        except (RuntimeError, URLError, TimeoutError):
            time.sleep(2)
    raise RuntimeError(f"Timed out waiting for {url}")


def env_file(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines()
                if line and not line.startswith("#") and "=" in line)


def write_private(path, content):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content)
    temporary.chmod(0o600)
    temporary.replace(path)


def central_start():
    if not (CENTRAL / "docker-compose.yml").exists():
        command("git", "clone", "--depth", "1", "--branch", "v2026.4.0",
                "--recurse-submodules", "--shallow-submodules",
                "https://github.com/getodk/central.git", str(CENTRAL))
    # Central's legacy PostgreSQL image requires this marker even on a fresh install.
    upgrade_marker = CENTRAL / "files/allow-postgres14-upgrade"
    if upgrade_marker.is_dir():
        raise RuntimeError(f"{upgrade_marker} must be an empty file")
    if not upgrade_marker.exists():
        upgrade_marker.touch()
    settings = CENTRAL / ".env"
    if not settings.exists():
        settings.write_text("DOMAIN=localhost\nSYSADMIN_EMAIL=rpcms-admin@example.test\n"
                            "SSL_TYPE=selfsign\nHTTP_PORT=18088\nHTTPS_PORT=18443\n")
    override = CENTRAL / "docker-compose.override.yml"
    if not override.exists():
        override.write_text('services:\n  nginx:\n    ports: !override\n'
                            '      - "127.0.0.1:18443:443"\n')
    command(*CENTRAL_COMPOSE, "up", "-d")
    for _ in range(60):
        result = subprocess.run((*CENTRAL_COMPOSE, "exec", "-T", "nginx", "cat",
                                 "/etc/selfsign/live/localhost/fullchain.pem"),
                                capture_output=True, text=True)
        if result.returncode == 0 and "BEGIN CERTIFICATE" in result.stdout:
            ca = CONNECTOR / "central-ca.pem"
            if not ca.exists() or ca.read_text() != result.stdout:
                ca.write_text(result.stdout)
            tls = ssl.create_default_context(cafile=str(ca))
            # Wait for the API, not the home page: nginx serves the page as soon
            # as it starts, while the backend is still checking its database and
            # answers 502 meanwhile. 401 (no login) means the API is up.
            wait_for(ODK_URL + "/v1/users/current", tls=tls, missing=(401,))
            return tls
        time.sleep(2)
    raise RuntimeError("ODK Central did not generate its localhost certificate")


def central_credentials(path, email):
    if not path.exists():
        write_private(path, f"URL={ODK_URL}\nEMAIL={email}\nPASSWORD={secrets.token_urlsafe(24)}\n")
    config = env_file(path)
    return {"email": config["EMAIL"], "password": config["PASSWORD"]}


def central_user(credentials, tls, *, promote=False):
    sessions = ODK_URL + "/v1/sessions"
    login = request(sessions, "POST", payload=credentials, tls=tls, missing=(401,))
    if login is None:
        cli = (*CENTRAL_COMPOSE, "exec", "-T", "service", "odk-cmd", "--email", credentials["email"])
        command(*cli, "user-create", input_text=credentials["password"] + "\n", capture=True)
        if promote:
            command(*cli, "user-promote", capture=True)
        login = request(sessions, "POST", payload=credentials, tls=tls)
    return login["token"]


def central_form(tls):
    credentials = central_credentials(STATE / "rpcms-odk-central-admin.txt", "rpcms-admin@example.test")
    token = central_user(credentials, tls, promote=True)
    try:
        projects = request(ODK_URL + "/v1/projects", token=token, tls=tls)
        for project in projects:
            form = request(f"{ODK_URL}/v1/projects/{project['id']}/forms/{FORM}",
                           token=token, tls=tls, missing=(404,))
            if form is not None:
                if not form.get("publishedAt"):
                    request(f"{ODK_URL}/v1/projects/{project['id']}/forms/{FORM}/draft/publish",
                            "POST", token=token, tls=tls)
                return project["id"]
        project = next((item for item in projects if item["name"] == PROJECT), None)
        if project is None:
            project = request(ODK_URL + "/v1/projects", "POST", payload={"name": PROJECT},
                              token=token, tls=tls)
        forms = f"{ODK_URL}/v1/projects/{project['id']}/forms"
        draft = request(f"{forms}/{FORM}/draft", token=token, tls=tls, missing=(404,))
        if draft is None:
            request(forms, "POST", data=(PMT / "rpcms-pmt-survey.xlsx").read_bytes(),
                    headers={"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             "X-XlsForm-FormId-Fallback": FORM}, token=token, tls=tls)
        request(f"{forms}/{FORM}/draft/publish", "POST", token=token, tls=tls)
        return project["id"]
    finally:
        request(ODK_URL + "/v1/sessions/current", "DELETE", token=token, tls=tls)


def central_viewer(project_id, tls):
    credentials = central_credentials(CONNECTOR / "central-viewer.txt", "rpcms-pmt-viewer@example.test")
    viewer_token = central_user(credentials, tls)
    session = ODK_URL + "/v1/sessions/current"
    actor = request(ODK_URL + "/v1/users/current", token=viewer_token, tls=tls)
    request(session, "DELETE", token=viewer_token, tls=tls)
    admin = central_credentials(STATE / "rpcms-odk-central-admin.txt", "rpcms-admin@example.test")
    token = central_user(admin, tls, promote=True)
    try:
        assignment = f"{ODK_URL}/v1/projects/{project_id}/assignments/viewer"
        viewers = request(assignment, token=token, tls=tls)
        if not any(viewer["id"] == actor["id"] for viewer in viewers):
            request(f"{assignment}/{actor['id']}", "POST", token=token, tls=tls)
    finally:
        request(session, "DELETE", token=token, tls=tls)
    return credentials


def postgres(container, database, sql, *variables):
    return command("docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", database,
                   "-qAt", "-v", "ON_ERROR_STOP=1", *variables, input_text=sql, capture=True).strip()


def staff_token(client_id, client_secret, grant, **extra):
    data = urlencode(dict(client_id=client_id, client_secret=client_secret, grant_type=grant, **extra))
    return request(TOKEN_URL, "POST", data=data.encode(),
                   headers={"Content-Type": "application/x-www-form-urlencoded"})["access_token"]


def sender_setup():
    base = "http://127.0.0.1:18091"
    token = staff_token("partner-management", "func-gate-pm-admin-secret", "client_credentials")
    partner = request(f"{base}/partners/{SENDER}", token=token, missing=(404,))
    if partner is not None:
        return
    public_pem = command("docker", "exec", "refugee-registry-staff-api", "python3", "-c", """
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
key = Ed25519PrivateKey.generate().public_key()
print(key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode(), end="")
""", capture=True)
    pending = request(base + "/partners/requests/onboarding", "POST", token=token, payload={
        "partner_id": SENDER, "name": "RPCM PMT Demo Connector",
        "keys": [{"public_key": public_pem, "algorithm": "EdDSA", "kid": "rpcms-pmt-demo"}],
    })
    request(f"{base}/partners/requests/{pending['id']}/approve", "POST", token=token,
            payload={"notes": "Local RPCM PMT demo setup"})


# The PMT mapping template, counted only while its uploaded file is still
# there. A setting that points at a removed document (reset-demo did that until
# 21 Dec 2026) is treated as missing, so the template is uploaded again and the
# seed points the setting at the new file.
TEMPLATE_QUERY = """
    SELECT t.template_document_id FROM incoming_templates t
    JOIN data_models m USING (data_model_id)
    JOIN g2p_register_definitions r USING (register_id)
    JOIN g2p_registry_documents d ON d.document_id = t.template_document_id
    WHERE m.data_model_mnemonic = 'ODK_PMT_UPDATE' AND r.register_mnemonic = 'RefugeeHousehold';
"""


def registry_setup(container):
    existing_template = postgres(container, "refugee_registry", TEMPLATE_QUERY)
    document_id = ""
    if not existing_template:
        token = staff_token("registry-staff-portal",
                            os.environ.get("RPCMS_AWE_CLIENT_SECRET", "func-gate-client-secret"),
                            "password", username="admin", password="admin", scope="openid")
        template = PMT / "odk-household-update.json.j2"
        boundary = secrets.token_hex(16)
        prefix = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"bucket\"\r\n\r\ntemplates\r\n"
                  f"--{boundary}\r\nContent-Disposition: form-data; name=\"documents\"; filename=\"{template.name}\"\r\n"
                  "Content-Type: application/octet-stream\r\n\r\n")
        body = prefix.encode() + template.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        reply = request("http://127.0.0.1:18082/documents/upload_documents", "POST", data=body, token=token,
                        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        if reply["response_header"]["response_status"] != "SUCCESS":
            raise RuntimeError(f"Registry rejected the PMT mapping template: {reply['response_header'].get('response_error_code', '')}")
        document_id = reply["response_body"]["response_payload"]["documents"][0]["document_id"]
    postgres(container, "refugee_registry", (REGISTRY / "seed/odk_pmt.sql").read_text(),
             "-v", f"template_document_id={document_id}")


def start_broker():
    # The connector uses host networking for Central's localhost certificate.
    # A dedicated loopback port survives platform Docker address changes.
    existing = inspect(BROKER)
    if not existing:
        command("docker", "run", "-d", "--name", BROKER, "--restart", "unless-stopped",
                "-p", "127.0.0.1:16379:6379", "-v", f"{BROKER}:/data",
                "redis:7-alpine", "redis-server", "--appendonly", "yes", capture=True)
    elif not existing["State"]["Running"]:
        command("docker", "start", BROKER, capture=True)
    for _ in range(20):
        if subprocess.run(["docker", "exec", BROKER, "redis-cli", "ping"],
                          capture_output=True, text=True).stdout.strip() == "PONG":
            return
        time.sleep(1)
    raise RuntimeError(f"Connector Redis failed to start. Check docker logs {BROKER}")


def connector_env(postgres_container):
    path = CONNECTOR / "deploy.env"
    config = env_file(path) if path.exists() else {}
    config.setdefault("CONNECTOR_DB_PASSWORD", secrets.token_hex(24))
    broker = "redis://127.0.0.1:16379/8"
    config.update(CONNECTOR_APP_HOST="127.0.0.1", CONNECTOR_APP_PORT="8050",
                  CONNECTOR_DB_DRIVER="postgresql+asyncpg", CONNECTOR_DB_HOSTNAME="127.0.0.1",
                  CONNECTOR_DB_PORT="15432", CONNECTOR_DB_USERNAME="rpcms_connector",
                  CONNECTOR_DB_DBNAME="rpcms_connector", CONNECTOR_PARTNER_INGEST_BASE_URL="http://127.0.0.1:18083",
                  CONNECTOR_CELERY_BROKER_URL=broker, CONNECTOR_CELERY_RESULT_BACKEND=broker,
                  SSL_CERT_FILE="/run/central-ca.pem")
    write_private(path, "".join(f"{key}={value}\n" for key, value in config.items()))
    # Pass the password on stdin, so it does not appear in process arguments.
    password = config["CONNECTOR_DB_PASSWORD"].replace("'", "''")
    postgres(postgres_container, "postgres", rf"""
        SELECT format('CREATE ROLE rpcms_connector LOGIN PASSWORD %L', '{password}')
        WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rpcms_connector') \gexec
        SELECT 'CREATE DATABASE rpcms_connector OWNER rpcms_connector'
        WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'rpcms_connector') \gexec
    """)
    return config


def connector_start(name, config, *role):
    existing = inspect(name)
    ca = str(CONNECTOR / "central-ca.pem")
    if existing:
        old_env = dict(item.split("=", 1) for item in existing["Config"]["Env"])
        cert_matches = any(mount["Source"] == ca and mount["Destination"] == "/run/central-ca.pem"
                           for mount in existing["Mounts"])
        if (existing["Config"]["Image"] == IMAGE and
                existing["Config"]["Cmd"] == list(role) and cert_matches and all(
                    old_env.get(key) == value for key, value in config.items())):
            if not existing["State"]["Running"]:
                command("docker", "start", name, capture=True)
            return
        command("docker", "rm", "-f", name, capture=True)
    command("docker", "run", "-d", "--name", name, "--restart", "unless-stopped",
            "--network", "host", "--env-file", str(CONNECTOR / "deploy.env"),
            "-v", f"{ca}:/run/central-ca.pem:ro", IMAGE, *role, capture=True)


def verify_poll(connector):
    if not connector["enabled"] or connector["paused"]:
        raise RuntimeError("PMT connector is disabled or paused. Check GET /connectors.")
    interval = json.loads(connector["source_config_json"]).get("poll_interval_seconds")
    if interval != DEMO_POLL_SECONDS:
        print("  Custom polling interval. Check GET /connectors for the next poll.")
        return
    for _ in range(25):
        current = request(f"{CONNECTOR_URL}/connectors/{connector['connector_id']}", timeout=5)
        if current["last_poll_at"] != connector["last_poll_at"]:
            if current["last_poll_status"] == "SUCCESS":
                print(f"  ODK poll succeeded. Submissions fetched: {current['last_poll_fetched']}")
                return
            if current["last_poll_error"]:
                raise RuntimeError("ODK poll failed. Check last_poll_error in GET /connectors.")
        time.sleep(2)
    raise RuntimeError(f"No successful ODK poll within 50 seconds. Check docker logs {CONTAINERS[1]}")


def start(postgres_container):
    CONNECTOR.mkdir(parents=True, exist_ok=True)
    print("==> starting ODK Central", flush=True)
    tls = central_start()
    project_id = central_form(tls)
    print("==> preparing Registry PMT ingestion and starting the official connector", flush=True)
    sender_setup()
    registry_setup(postgres_container)
    start_broker()
    config = connector_env(postgres_container)
    connector_start(CONTAINERS[0], config, "api")
    wait_for(CONNECTOR_URL + "/health/ready")
    connectors = request(CONNECTOR_URL + "/connectors")
    for item in connectors:
        source = json.loads(item.get("source_config_json") or "{}")
        if (item["data_model_mnemonic"] == "ODK_PMT_UPDATE" and
                source.get("project_id") == project_id and source.get("form_id") == FORM):
            if item.get("g2p_sender_id") == SENDER and source.get("poll_interval_seconds") == 60:
                source["poll_interval_seconds"] = DEMO_POLL_SECONDS
                item = request(f"{CONNECTOR_URL}/connectors/{item['connector_id']}", "PATCH",
                               payload={"source_config_json": json.dumps(source)})
            break
    else:
        credentials = central_viewer(project_id, tls)
        item = request(CONNECTOR_URL + "/connectors", "POST", payload={
            "name": "RPCM PMT Survey", "platform": "odk", "transport_type": "odk_central",
            "auth_type": "odk_session", "data_model_mnemonic": "ODK_PMT_UPDATE",
            "g2p_sender_id": SENDER, "g2p_register_mnemonic": "RefugeeHousehold",
            "source_config_json": json.dumps({"base_url": ODK_URL, "project_id": project_id,
                                              "form_id": FORM, "poll_interval_seconds": DEMO_POLL_SECONDS}),
            "auth_secret_json": json.dumps(credentials),
        })
    connector_start(CONTAINERS[1], config, "python", "-c", WORKER_BOOTSTRAP)
    verify_poll(item)
    print(f"  PMT survey     {ODK_URL}/projects/{project_id}/forms/{FORM}/submissions")
    print(f"  ODK login      {STATE / 'rpcms-odk-central-admin.txt'}")
    print(f"  Connector API  {CONNECTOR_URL}/docs")


def submission_path(project_id, form_id, instance_id):
    return (f"/projects/{project_id}/forms/{quote(form_id, safe='')}"
            f"/submissions/{quote(instance_id, safe='')}")


def clear_submissions(api, go):
    """[(project, form, count)] of the submissions still in Central, in every
    project and form; with `go`, each is moved to Central's trash.

    The trash is what Central's own Delete uses: a submission stays restorable
    there until Central purges it. The connector keeps its checkpoint, so an
    old survey is never sent to the registry again. `api(path, method)` calls
    Central's /v1 API.
    """
    found = []
    for project in api("/projects"):
        for form in api(f"/projects/{project['id']}/forms"):
            form_id = form["xmlFormId"]
            submissions = api(f"/projects/{project['id']}/forms/{quote(form_id, safe='')}"
                              f"/submissions")
            if not submissions:
                continue
            if go:
                for submission in submissions:
                    api(submission_path(project["id"], form_id, submission["instanceId"]),
                        "DELETE")
            found.append((project["name"], form_id, len(submissions)))
    return found


def submissions(go):
    """reset-demo's ODK step: list, or with `go` clear, Central's submissions.

    Runs on the host, because reset_demo.py runs in a registry container that
    cannot reach Central. Leaves Central alone if it is not running.
    """
    print("\nODK Central (survey submissions)")
    nginx = inspect("rpcms-odk-central-nginx-1")
    ca = CONNECTOR / "central-ca.pem"
    admin = STATE / "rpcms-odk-central-admin.txt"
    if not (nginx and nginx["State"]["Running"] and ca.exists() and admin.exists()):
        print("  ODK Central is not running here: its submissions were left alone.")
        return
    tls = ssl.create_default_context(cafile=str(ca))
    config = env_file(admin)
    token = request(ODK_URL + "/v1/sessions", "POST", tls=tls,
                    payload={"email": config["EMAIL"], "password": config["PASSWORD"]})["token"]
    try:
        found = clear_submissions(
            lambda path, method="GET": request(ODK_URL + "/v1" + path, method,
                                               token=token, tls=tls), go)
    finally:
        request(ODK_URL + "/v1/sessions/current", "DELETE", token=token, tls=tls)
    if not found:
        print("  nothing to remove")
        return
    for project, form, count in found:
        print(f"  {count:>6}  {project} / {form}")
    total = sum(count for *_, count in found)
    if go:
        print(f"  {total} submission(s) moved to Central's trash (restorable there until "
              "Central purges it). The connector will not send them again.")
    else:
        print(f"  {total} submission(s) would be moved to Central's trash by "
              "./run.sh reset-demo --yes")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "stop", "submissions"))
    parser.add_argument("--postgres", default="func-gate-rp-postgres-1")
    parser.add_argument("--redis", help=argparse.SUPPRESS)  # Compatible with older run.sh versions.
    # reset-demo's own flags, passed through by run.sh (scripts/reset_demo.py
    # ALIASES): --yes clears, --orphans leaves ODK alone.
    parser.add_argument("--yes", "-y", "--force", action="store_true")
    parser.add_argument("--orphans", "--orphan", "--orphaned", action="store_true")
    return parser.parse_args(argv)


def stop():
    for name in reversed((BROKER, *CONTAINERS)):
        container = inspect(name)
        if container and container["State"]["Running"]:
            command("docker", "stop", name, capture=True)
    if (CENTRAL / "docker-compose.yml").exists():
        command(*CENTRAL_COMPOSE, "stop")


if __name__ == "__main__":
    os.umask(0o077)
    args = parse_args()
    try:
        if args.action == "start":
            start(args.postgres)
        elif args.action == "stop":
            stop()
        elif not args.orphans:
            submissions(args.yes)
    except (RuntimeError, URLError, subprocess.CalledProcessError, TimeoutError, KeyError) as error:
        # CalledProcessError may include environment arguments. Report its command only.
        message = f"{error.cmd[0]} failed with exit code {error.returncode}" if isinstance(
            error, subprocess.CalledProcessError) else str(error)
        print(f"ODK setup: {message}", file=sys.stderr)
        sys.exit(1)
