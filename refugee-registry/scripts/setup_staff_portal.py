"""Grant the local staff admin access to launch external applications."""

from pathlib import Path
import subprocess
import sys

from setup_awe_ui import staff_realm_admin


LINK_CLIENTS = (
    "rpcms-pbms",
    "rpcms-odk-central",
    "openg2p-superset",
    "rpcms-registry-connector",
    "keycloak",
    "rpcms-registry-api",
    "rpcms-iam-api",
    "rpcms-partner-management-api",
)
LINK_ROLE = "open-link"


def setup():
    staff = staff_realm_admin()
    users = staff("/users?username=admin&exact=true")
    if not users:
        raise RuntimeError("The local staff admin must be seeded before starting the Staff Portal.")

    # IAM uses an existing administrative role in its permission catalog.
    # Only the local staff administrator receives it.
    client_roles = {name: LINK_ROLE for name in LINK_CLIENTS}
    client_roles["iam-staff-ui"] = "IAM_ADMIN"
    for client_name, role_name in client_roles.items():
        clients_path = f"/clients?clientId={client_name}"
        clients = staff(clients_path)
        if not clients:
            staff("/clients", "POST", {
                "clientId": client_name,
                "name": f"Staff Portal link for {client_name}",
                "protocol": "openid-connect",
                "enabled": True,
                "bearerOnly": True,
                "standardFlowEnabled": False,
                "directAccessGrantsEnabled": False,
                "serviceAccountsEnabled": False,
            })
            clients = staff(clients_path)
        client_id = clients[0]["id"]
        roles_path = f"/clients/{client_id}/roles"
        if not any(role["name"] == role_name for role in staff(roles_path)):
            staff(roles_path, "POST", {"name": role_name})

        mappings = f"/users/{users[0]['id']}/role-mappings/clients/{client_id}"
        if not any(role["name"] == role_name for role in staff(mappings)):
            staff(mappings, "POST", [staff(f"{roles_path}/{role_name}")])


if __name__ == "__main__":
    setup()
    seed = Path(__file__).resolve().parents[1] / "seed" / "staff_portal.sql"
    with seed.open("rb") as sql:
        subprocess.run([
            "docker", "exec", "-i", sys.argv[1], "psql", "-U", "postgres", "-d", "iam_service",
            "-v", "ON_ERROR_STOP=1", "-f", "-",
        ], stdin=sql, check=True)
