#!/usr/bin/env python3
"""Provision the local Superset dashboard against the running RPCMS databases."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
import urllib.error
import urllib.request

REPORTING = Path(__file__).resolve().parents[1] / "superset"
STATE = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "rpcms-superset"
CREDENTIALS = STATE / "credentials.env"
PBMS_POSTGRES = "refugee-pbms-postgres"
URL = "http://localhost:8088"


def provision_credentials():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(CREDENTIALS, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as credentials:
            for key in ("RPCMS_REPORTING_PASSWORD", "RPCMS_SUPERSET_SECRET",
                        "RPCMS_SUPERSET_ADMIN_PASSWORD"):
                credentials.write(f"{key}={secrets.token_hex(24)}\n")
    return dict(line.split("=", 1) for line in CREDENTIALS.read_text().splitlines())


def networks(container):
    listing = subprocess.check_output(
        ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", container],
        text=True,
    )
    return set(json.loads(listing))


def setup_views(container, database, sql_file, password):
    role_sql = r"""
SELECT 'CREATE ROLE rpcms_reporting LOGIN' WHERE NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname = 'rpcms_reporting'
) \gexec
ALTER ROLE rpcms_reporting PASSWORD :'reporting_password';
ALTER ROLE rpcms_reporting SET default_transaction_read_only = on;
"""
    grants = """
REVOKE ALL ON SCHEMA rpcms_reporting FROM PUBLIC;
GRANT USAGE ON SCHEMA rpcms_reporting TO rpcms_reporting;
GRANT SELECT ON ALL TABLES IN SCHEMA rpcms_reporting TO rpcms_reporting;
"""
    if database == "refugee_registry":
        # Master Data lives in a separate database. Refresh only the location lookup.
        codes = subprocess.check_output([
            "docker", "exec", container, "psql", "-U", "postgres", "-d", "master_data",
            "-At", "-c", "SELECT coalesce(json_object_agg(level_value_id, level_value_mnemonic), '{}') "
            "FROM g2p_geo_level_values WHERE level_id = 'lvl-settlement'",
        ], text=True).strip()
        role_sql += "SET LOCAL rpcms.settlements = '" + codes.replace("'", "''") + "';\n"
    sql = f"\\set reporting_password {password}\n" + role_sql + sql_file.read_text() + grants
    subprocess.run(
        ["docker", "exec", "-i", container, "psql", "-U", "postgres", "-d", database,
         "-q", "-1", "-v", "ON_ERROR_STOP=1", "-f", "-"],
        check=True, text=True, input=sql,
    )


def wait_for_superset():
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(URL + "/health", timeout=3) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(2)
    raise RuntimeError("Superset did not become healthy. Check docker logs rpcms-reporting-superset-1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "stop"))
    parser.add_argument("--postgres", required=True)
    args = parser.parse_args()
    compose = ["docker", "compose", "-f", str(REPORTING / "compose.yaml")]

    if args.action == "stop":
        if CREDENTIALS.exists():
            # Stop does not attach containers to the network.
            subprocess.run([*compose, "stop"], check=True, env={
                **os.environ,
                "RPCMS_REPORTING_ENV": str(CREDENTIALS),
                "RPCMS_REPORTING_NETWORK": "unused-on-stop",
            })
        return

    shared = networks(args.postgres) & networks(PBMS_POSTGRES)
    if not shared:
        raise RuntimeError("Start Registry and PBMS before starting Superset.")

    credentials = provision_credentials()
    environment = {
        **os.environ,
        "RPCMS_REPORTING_ENV": str(CREDENTIALS),
        "RPCMS_REPORTING_NETWORK": sorted(shared)[0],
    }
    for container, database, sql in (
        (args.postgres, "refugee_registry", "registry.sql"),
        (PBMS_POSTGRES, "pbms", "pbms.sql"),
    ):
        setup_views(container, database, REPORTING / sql, credentials["RPCMS_REPORTING_PASSWORD"])

    subprocess.run([
        *compose, "run", "--rm", "--no-deps", "--build",
        "-e", f"RPCMS_REGISTRY_POSTGRES={args.postgres}",
        "--entrypoint", "/bin/sh", "superset", "-ec",
        "superset db upgrade && superset init && python /opt/rpcms/bootstrap.py",
    ], check=True, env=environment)
    subprocess.run([*compose, "up", "-d"], check=True, env=environment)
    wait_for_superset()
    print(f"Dashboard    {URL}/superset/dashboard/rpcms-national-dashboard/")
    print(f"Sign in as admin. Password is RPCMS_SUPERSET_ADMIN_PASSWORD in {CREDENTIALS}")


if __name__ == "__main__":
    main()
