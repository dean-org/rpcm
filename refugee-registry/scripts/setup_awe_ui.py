"""Register the official AWE Admin UI with the local staff realm."""

import json
import urllib.error
import urllib.parse
import urllib.request


KEYCLOAK = "http://localhost:18080"
PORTAL = "http://localhost:18115"
CLIENT_ID = "rpcms-awe-admin-ui"


def request(path, method="GET", data=None, token=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json" if token else "application/x-www-form-urlencoded"
        data = (json.dumps(data) if token else urllib.parse.urlencode(data)).encode()
    query = urllib.request.Request(KEYCLOAK + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(query, timeout=10) as response:
            body = response.read()
            return json.loads(body) if body else None
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Keycloak returned HTTP {error.code} for {method} {path}") from error


def staff_realm_admin():
    token = request("/realms/master/protocol/openid-connect/token", "POST", {
        "grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": "admin",
    })["access_token"]

    def staff(path, method="GET", data=None):
        return request("/admin/realms/staff" + path, method, data, token)

    return staff


def setup():
    staff = staff_realm_admin()
    users = staff("/users?username=admin&exact=true")
    if not users:
        raise RuntimeError("The local staff admin must be seeded before starting the AWE UI.")

    clients = staff(f"/clients?clientId={CLIENT_ID}")
    if clients:
        client = staff(f"/clients/{clients[0]['id']}")
        redirect_uris = client.get("redirectUris") or []
        web_origins = client.get("webOrigins") or []
        if not client.get("publicClient"):
            raise RuntimeError(f"Keycloak client {CLIENT_ID} must be public to serve the AWE UI.")
        attributes = client.get("attributes") or {}
        updated = {
            **client,
            "redirectUris": list(dict.fromkeys([*redirect_uris, f"{PORTAL}/*"])),
            "webOrigins": list(dict.fromkeys([*web_origins, PORTAL])),
            "attributes": {**attributes, "pkce.code.challenge.method": "S256"},
        }
        if updated != client:
            staff(f"/clients/{client['id']}", "PUT", updated)
    else:
        staff("/clients", "POST", {
            "clientId": CLIENT_ID,
            "name": "AWE Admin Portal",
            "enabled": True,
            "protocol": "openid-connect",
            "publicClient": True,
            "standardFlowEnabled": True,
            "directAccessGrantsEnabled": False,
            "redirectUris": [f"{PORTAL}/*"],
            "webOrigins": [PORTAL],
            "attributes": {"pkce.code.challenge.method": "S256"},
        })

    client_id = staff(f"/clients?clientId={CLIENT_ID}")[0]["id"]
    role_path = f"/clients/{client_id}/roles"
    existing = {role["name"]: role for role in staff(role_path)}
    for name in ("AWE_ADMIN", "AWE_VIEWER"):
        if name not in existing:
            staff(role_path, "POST", {"name": name})

    mappings = f"/users/{users[0]['id']}/role-mappings/clients/{client_id}"
    if not any(role["name"] == "AWE_ADMIN" for role in staff(mappings)):
        staff(mappings, "POST", [staff(f"{role_path}/AWE_ADMIN")])


if __name__ == "__main__":
    setup()
