"""Fail the release when the rendered platform ignores RPCMS values."""
import os
import sys
import yaml

name = sys.argv[1]
text = sys.stdin.read()
if any(value in text for value in ("CHANGE_ME", "func-gate-", "refugee-mock-", "<no value>", ":0.0.0-develop", "localhost:18116")):
    sys.exit(f"{name}: unresolved or local deployment settings")
images = set()
env = {}
for obj in yaml.safe_load_all(text):
    if not obj or obj.get("kind") not in {"Deployment", "Job", "StatefulSet"}:
        continue
    for container in obj["spec"]["template"]["spec"]["containers"]:
        images.add(container["image"])
        for entry in container.get("env") or []:
            env[entry["name"]] = entry
expected = {
    "refugee-registry": ["rpcms-staff-ui", "rpcms-staff-api", "rpcms-partner-api", "rpcms-celery", "rpcms-db-seed"],
    "pbms": ["pbms-odoo", "pbms-celery", "pbms-staff-portal-api"],
    "connector": [],
    "rpcms-reporting": ["rpcms-reporting"],
}
for image in expected[name]:
    ref = f"{os.environ['RPCMS_REPOSITORY']}/{image}:{os.environ['RPCMS_TAG']}"
    if ref not in images:
        sys.exit(f"Missing image {ref}")
if name == "refugee-registry":
    for app in ("worker", "beat"):
        if f"openg2p_registry_refugee_extension.ingestion_pipeline.{app}.celery_app" not in text:
            sys.exit(f"Missing PMT {app}")
    keys = ["RPCMS_AWE_CLIENT_SECRET", "REFUGEE_PBMS_DB_DSN"]
elif name == "pbms":
    keys = ["REGISTRY_ADAPTERS_REFUGEE_HOUSEHOLD_CONNECTION_STRING"]
elif name == "rpcms-reporting":
    keys = ["RPCMS_SUPERSET_SECRET", "RPCMS_SUPERSET_METADATA_URI"]
    if "RPCMS_SUPERSET_ADMIN_PASSWORD" in env:
        sys.exit("Superset setup password leaked to web container")
else:
    keys = []
    if "openg2p/registry-connector-api:1.0.0" not in images or "http://refugee-registry-partner-api." not in text:
        sys.exit("Connector image or Partner API destination mismatch")
for key in keys:
    if not env.get(key, {}).get("valueFrom", {}).get("secretKeyRef"):
        sys.exit(f"Missing Secret reference for {key}")
print(f"{name}: rendered configuration verified")
