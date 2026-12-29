#!/usr/bin/env bash
# Refugee Registry — run it locally.
#
#   ./run.sh                  start everything (platform, registry, PBMS, ODK, mocks)
#   ./run.sh stop             stop everything (data kept)
#   ./run.sh status           what is running, and the URLs
#   ./run.sh pbms             start only the real PBMS stack
#   ./run.sh superset         set up and start the local reporting dashboard
#   ./run.sh odk              start or repair ODK and its connector for the running Registry
#   ./run.sh awe              start the AWE Admin UI
#   ./run.sh portal           start the OpenG2P Staff Portal
#   ./run.sh seed             re-apply the register metadata (forms, sections)
#   ./run.sh seed-master-data re-apply locations + code lists (idempotent)
#   ./run.sh demo-seed        load the demo dataset (idempotent, non-destructive)
#   ./run.sh reset-demo       show what a reset would remove (changes nothing)
#   ./run.sh reset-demo --yes remove the demo data and start over
#   ./run.sh reset-demo --orphans [--yes]   clear only stale approval tasks
#   ./run.sh test             run the test suite inside the registry image
#   ./run.sh import ...       bulk household import from a CSV
#                             (template|fields|upload|columns|list|show|lines|
#                              auth|submit|discard)
#   ./run.sh assign ...       enrol registered households in programmes (several
#                             each, never the same benefit twice) or withdraw
#                             them; the partners follow from their zone
#                             (overview|partners|locations|programmes|pool|
#                             enrolled|to-programme|withdraw|history)
#   ./run.sh ui               build and run the staff UI with the RPCMS screens
#   ./run.sh esignet          start eSignet + MOCK BIMS (biometric authentication
#                             at distribution), build the MOCK scanner, register PBMS
#   ./run.sh scanner          the MOCK scanner (MOSIP MockMDS), in a terminal of
#                             its own: at every Scan and Verify it asks who is at it
#   ./run.sh esignet-stop     stop them (data kept)
#   ./run.sh esignet-check [ID [who]]   one biometric login, no browser
#
# The extension needs the OpenG2P platform stack underneath (postgres,
# keycloak, minio, master-data, IAM, AWE, id-generator). PLATFORM_DIR points at
# a registry-platform checkout whose functional-testing compose provides it.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM_DIR="${PLATFORM_DIR:-$HERE/../dev/ref-stack/registry-platform}"
PLATFORM_PROJECT="${PLATFORM_PROJECT:-func-gate-rp}"
GATE="$PLATFORM_DIR/functional-testing/docker/docker-compose.gate.yaml"
PBMS_COMPOSE="$HERE/docker-compose.pbms.yaml"
PG=func-gate-rp-postgres-1
DB=refugee_registry
MD="$HERE/refugee-extension/src/openg2p_registry_refugee_extension/meta_data/register-metadata"

psql_() { docker exec "$PG" psql -U postgres "$@"; }

platform_up() {
  [ -f "$GATE" ] || {
    echo "No platform stack at $PLATFORM_DIR" >&2
    echo "Run ./setup.sh in the project root first (or set PLATFORM_DIR)." >&2
    exit 1; }

  # A STOPPED stack is started again, never rebuilt. The platform's own
  # run-compose-gate.sh begins with `docker compose down -v`, which would
  # DESTROY the volumes: the refugee registry database (partners, households,
  # the ledger), Keycloak's users and all of Master Data. That is only
  # acceptable the very first time, when there is nothing to lose.
  if docker container inspect "$PG" >/dev/null 2>&1; then
    echo "==> starting the existing platform stack (all data kept)"
    # RPCMS supplies its own Registry containers in a separate Compose project.
    # Starting the whole gate makes Compose require its absent staff-api for staff-ui.
    docker compose -p "$PLATFORM_PROJECT" -f "$GATE" start \
      postgres redis minio keycloak master-data-api id-generator awe \
      pm-staff-api pm-partner-api consent-manager-api consent-manager-partner-api \
      iam-staff-portal-api
    echo "    waiting for postgres"
    for _ in $(seq 1 60); do
      docker exec "$PG" pg_isready -U postgres >/dev/null 2>&1 && return
      sleep 2
    done
    echo "    postgres did not come up: docker logs $PG" >&2
    return 1
  fi

  echo "==> creating the OpenG2P platform stack (a few minutes, first run only)"
  ( cd "$PLATFORM_DIR" && FUNC_SKIP_API=1 FUNC_SKIP_UI=1 FUNC_SKIP_TEARDOWN=1 \
      ./functional-testing/docker/run-compose-gate.sh )
}

db_up() {
  echo "==> database $DB"
  psql_ -tAc "select 1 from pg_database where datname='$DB'" | grep -q 1 \
    || psql_ -q -c "CREATE DATABASE $DB OWNER registry_user"
  # pg_trgm backs the platform's search_text index.
  psql_ -d "$DB" -q -c "CREATE EXTENSION IF NOT EXISTS pg_trgm"
}

seed_master_data() {
  # Locations (Region > District > Settlement > Zone) and the SECTOR /
  # ASSISTANCE_TYPE code lists. The platform stack wipes Master Data whenever it
  # is recreated, so this runs on every start. Idempotent.
  echo "==> seeding Master Data (locations + code lists)"
  docker cp "$HERE/seed/master_data.sql" "$PG:/tmp/md.sql" >/dev/null
  docker exec "$PG" psql -U master_data_user -d master_data -q -v ON_ERROR_STOP=1 -f /tmp/md.sql
  docker exec "$PG" rm -f /tmp/md.sql
  docker exec "$PG" psql -U master_data_user -d master_data -tAc \
    "select '    locations: '||count(*) from g2p_geo_level_values"
}

pbms_stale() {
  # Does any PBMS container still run an older build than the image we just
  # made? `build` produces a new image but `docker compose start` reuses the
  # existing container, so without this check an edit to the RPCMS addon is
  # built and then silently NOT loaded - Odoo keeps serving the old code.
  local name image want have
  while read -r name image; do
    [ -n "$name" ] || continue
    want=$(docker image inspect -f '{{.Id}}' "$image" 2>/dev/null) || continue
    have=$(docker inspect -f '{{.Image}}' "$name" 2>/dev/null) || continue
    [ "$want" != "$have" ] && return 0
  done <<'SERVICES'
refugee-pbms-odoo refugee-pbms-odoo:local
refugee-pbms-staff-api refugee-pbms-staff-api:local
refugee-pbms-celery-worker refugee-pbms-celery:local
refugee-pbms-celery-beat refugee-pbms-celery:local
SERVICES
  return 1
}

build_image() {
  # build_image COMPOSE_FILE SERVICE - build one image, once more if it fails.
  #
  # The builds download from PyPI / apt / apk, and one dropped connection used
  # to end the whole start (`set -e`) after the registry containers had already
  # been taken down - leaving nothing RPCMS running and, for PBMS, no message
  # (its build output went to /dev/null). A second attempt reuses every cached
  # layer, so it only redoes the step that failed. The log is kept and its end
  # printed if both attempts fail, so the real error is on screen.
  local file="$1" svc="$2" log
  log="$(mktemp -t "rpcms-build-$svc.XXXXXX")"
  for attempt in 1 2; do
    if docker compose -f "$file" build "$svc" >"$log" 2>&1; then
      rm -f "$log"; return 0
    fi
    [ "$attempt" = 1 ] && echo "    $svc failed to build - retrying once (often a network blip)"
  done
  echo "!! $svc did not build. The end of its log ($log):" >&2
  tail -n 40 "$log" >&2
  return 1
}

pbms_up() {
  echo "==> the real OpenG2P PBMS (Odoo :8069, staff API :18070)"
  for svc in pbms-odoo pbms-staff-api pbms-celery-worker; do
    build_image "$PBMS_COMPOSE" "$svc"
  done
  if docker ps -a --format '{{.Names}}' | grep -q '^refugee-pbms-odoo$' \
     && ! docker ps --format '{{.Names}}' | grep -q '^refugee-pbms-odoo$' \
     && docker inspect -f '{{(index (index .HostConfig.PortBindings "8069/tcp") 0).HostPort}}' refugee-pbms-odoo | grep -qx 8069 \
     && ! pbms_stale; then
    # Stopped, not gone, and the images have not changed: start it. `up
    # --force-recreate` would be fine for the data (named volumes survive), but
    # recreating Odoo costs minutes.
    docker compose -f "$PBMS_COMPOSE" start >/dev/null 2>&1 || \
      docker compose -f "$PBMS_COMPOSE" up -d >/dev/null
  else
    pbms_stale && echo "    the code changed: recreating the PBMS containers"
    docker compose -f "$PBMS_COMPOSE" up -d >/dev/null
  fi
  echo "    waiting for Odoo (first start bootstraps the database: a few minutes)"
  for _ in $(seq 1 90); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 http://localhost:8069/web/login)" = "200" ] && break
    sleep 4
  done
}

pbms_addon() {
  # Install (first time) or upgrade the RPCMS addons in PBMS's Odoo, then pull
  # locations from Master Data and publish the programme / partner lists the
  # registry's household form offers.
  #
  # ALL FIVE THAT THE IMAGE CARRIES, in dependency order. Only
  # g2p_refugee_programme used to be upgraded here, so an edit to the registry
  # type enum or to the registry addon's menus and views was built into the
  # image and then never applied to the database - the old menus and selection
  # values simply stayed. pbms_theme_extension was missed the same way: its CSS
  # and JS are assets, and Odoo only rebuilds an asset bundle when the module
  # that owns it is upgraded, so a theme fix sat in the image unused.
  echo "==> PBMS addons (install / upgrade)"
  python3 - <<'PY'
import json, urllib.request
def rpc(service, method, *args):
    req = urllib.request.Request("http://localhost:8069/jsonrpc", json.dumps(
        {"jsonrpc": "2.0", "method": "call", "id": 1,
         "params": {"service": service, "method": method, "args": list(args)}}).encode(),
        {"content-type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=600))
    if r.get("error"):
        raise SystemExit("    PBMS: " + ((r["error"].get("data") or {}).get("message") or str(r["error"])))
    return r.get("result")
uid = rpc("common", "login", "pbms", "admin", "admin")
ex = lambda m, f, *a, **k: rpc("object", "execute_kw", "pbms", uid, "admin", m, f, list(a), k)
ex("ir.module.module", "update_list")
for name in ("pbms_theme_extension", "g2p_registry_type_addon",
             "g2p_registry_addon", "g2p_beneficiary_authentication",
             "g2p_refugee_programme"):
    found = ex("ir.module.module", "search_read", [["name", "=", name]], fields=["state"])
    if not found:
        raise SystemExit(f"    PBMS: addon {name} is not in the image")
    mod = found[0]
    ex("ir.module.module", "button_immediate_upgrade" if mod["state"] == "installed"
       else "button_immediate_install", [mod["id"]])
    print(f"    {name}: {'upgraded' if mod['state'] == 'installed' else 'installed'}")
# Migrate only the old local defaults. The eSignet XML uses noupdate.
old_url = "http://localhost:18069"
new_url = "http://localhost:8069"
if ex("ir.config_parameter", "get_param", "web.base.url") == old_url:
    ex("ir.config_parameter", "set_param", "web.base.url", new_url)
callback = "/g2p_beneficiary_auth/callback"
provider = "g2p.beneficiary.auth.provider"
ids = ex(provider, "search", [["redirect_uri", "=", old_url + callback]])
if ids:
    ex(provider, "write", ids, {"redirect_uri": new_url + callback})
# A fresh Odoo gives `admin` the Odoo settings but NO PBMS role, so on a new
# machine the sync below was refused and the whole start stopped here. These
# roles imply every viewer / editor / approver group under them.
roles = ["program_super_administration", "program_administration",
         "enrolment_operation", "enrolment_approval", "disbursement_operation",
         "disbursement_approval", "service_provider_operation"]
groups = ex("ir.model.data", "search_read",
            [["module", "=", "g2p_pbms"], ["model", "=", "res.groups"],
             ["name", "in", ["group_" + r for r in roles]]], fields=["res_id"])
if len(groups) != len(roles):
    raise SystemExit("    PBMS: some PBMS roles are missing, cannot set up admin")
ex("res.users", "write", [uid], {"groups_id": [[4, g["res_id"]] for g in groups]})
print("    admin has the PBMS roles")
ex("g2p.refugee.location", "rpcms_sync_from_master_data")
ex("g2p.program.definition", "rpcms_publish_to_master_data")
print("    locations synced; programme lists published")
PY
}

ESIGNET_COMPOSE="$HERE/docker-compose.esignet.yaml"

esignet_up() {
  # MOSIP eSignet 1.8.0 + MOCK UNHCR BIMS, for biometric authentication at
  # distribution; the MOCK scanner (MOSIP MockMDS) is built here and run by
  # ./run.sh scanner. Then PBMS is (re-)registered as an eSignet client: PBMS
  # holds the key, eSignet gets the public half.
  echo "==> eSignet (biometric authentication at distribution)"
  docker network inspect "${PLATFORM_NETWORK:-func-gate-rp_default}" >/dev/null 2>&1 || {
    echo "    the platform is not running: start it first with ./run.sh" >&2; exit 1; }
  echo "    building the mocks: BIMS, and the scanner (MockMDS; first build ~2 min)"
  docker compose -f "$ESIGNET_COMPOSE" build mock-bims mock-mds >/dev/null
  # eSignet's start script unzips its HSM client into the container's own
  # filesystem. Started a second time (a reboot, a crash, `docker start`), it
  # finds the files there, unzip stops to ask "replace?", gets no answer, and
  # the container restarts in a loop (11 Dec 2026). So unless eSignet is
  # already up, it gets a fresh container. Its data is in the volumes.
  local esignet_up_now=""
  [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 \
        http://localhost:18110/.well-known/openid-configuration)" = "200" ] && esignet_up_now=1
  # --remove-orphans: the scanner used to be refugee-mock-sbi (until 16 Dec 2026).
  docker compose -f "$ESIGNET_COMPOSE" up -d --remove-orphans >/dev/null
  # Until 17 Dec 2026 `up` also started the scanner, in the background. It now
  # runs only in a terminal (./run.sh scanner): remove such a leftover.
  if [ "$(docker inspect -f '{{index .Config.Labels "com.docker.compose.oneoff"}}' \
          refugee-mock-mds 2>/dev/null)" = "False" ]; then
    docker rm -f refugee-mock-mds >/dev/null
  fi
  [ -n "$esignet_up_now" ] || \
    docker compose -f "$ESIGNET_COMPOSE" up -d --force-recreate --no-deps esignet >/dev/null
  # The platform recreates its network on every start: re-attach the login
  # page (PBMS reaches eSignet through it).
  docker compose -f "$ESIGNET_COMPOSE" up -d --force-recreate --no-deps esignet-ui >/dev/null
  echo "    waiting for eSignet"
  local ok=""
  for _ in $(seq 1 60); do
    if [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 \
          http://localhost:18110/.well-known/openid-configuration)" = "200" ]; then ok=1; break; fi
    sleep 4
  done
  [ -n "$ok" ] || { echo "    eSignet did not come up: docker logs refugee-esignet" >&2; exit 1; }
  echo "==> registering PBMS with eSignet"
  python3 - <<'PY'
import json, urllib.request
def rpc(service, method, *args):
    req = urllib.request.Request("http://localhost:8069/jsonrpc", json.dumps(
        {"jsonrpc": "2.0", "method": "call", "id": 1,
         "params": {"service": service, "method": method, "args": list(args)}}).encode(),
        {"content-type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    if r.get("error"):
        raise SystemExit("    PBMS: " + ((r["error"].get("data") or {}).get("message") or str(r["error"])))
    return r.get("result")
uid = rpc("common", "login", "pbms", "admin", "admin")
ex = lambda m, f, *a, **k: rpc("object", "execute_kw", "pbms", uid, "admin", m, f, list(a), k)
pid = ex("ir.model.data", "search_read", [["module", "=", "g2p_refugee_programme"],
         ["name", "=", "rpcms_esignet_provider"]], fields=["res_id"])
if not pid:
    raise SystemExit("    PBMS: no eSignet provider - run ./run.sh pbms first (installs the addon)")
client = ex("g2p.beneficiary.auth.provider", "action_register_client", [pid[0]["res_id"]])
print(f"    PBMS is eSignet client {client}")
PY
  cat <<'URLS'

  eSignet login page  http://localhost:18110
  MOCK BIMS           http://localhost:18112/__mock__/log   (why each match passed / failed)

  Start the MOCK scanner in a terminal of its own:   ./run.sh scanner
  At every Scan and Verify it asks there who is at the scanner (a ProGres ID).

  In PBMS, open an ACTIVE cycle with entitlements and press Distribution: on a
  person's row press Verify, type the COLLECTOR's ProGres ID on the eSignet page
  (the recipient's own, or the adult collecting for a child), Scan and Verify,
  allow sharing the ID, then Mark distributed (prints the receipt).
  Check eSignet headless: ./run.sh esignet-check
URLS
}

scanner() {
  # The MOCK scanner (MOSIP MockMDS) in the foreground, on 127.0.0.1:4501 where
  # eSignet's login page looks for it. At every Scan and Verify it asks, in this
  # terminal, for the ProGres ID of the person at the scanner (RPCMS patch 3,
  # mocks/mock-mds/README.md). Ctrl+C stops it.
  [ -t 0 ] && [ -t 1 ] || { echo "run it in a terminal: it asks who is at the scanner" >&2; exit 1; }
  docker ps --format '{{.Names}}' | grep -qx refugee-mock-bims || {
    echo "eSignet is not running: ./run.sh esignet first" >&2; exit 1; }
  if docker ps --format '{{.Names}}' | grep -qx refugee-mock-mds; then
    echo "the scanner already runs (in another terminal?). To stop it: docker rm -f refugee-mock-mds" >&2
    exit 1
  fi
  docker rm -f refugee-mock-mds >/dev/null 2>&1 || true   # a stopped leftover
  docker image inspect refugee-mock-mds:local >/dev/null 2>&1 || {
    echo "==> building the MOCK scanner (first build ~2 min)"
    docker compose -f "$ESIGNET_COMPOSE" build mock-mds; }
  exec docker compose -f "$ESIGNET_COMPOSE" run --rm --no-deps --service-ports \
    --name refugee-mock-mds mock-mds
}

esignet_check() {
  # One biometric login through the real eSignet, no browser (scripts/esignet_smoke.py).
  # MODALITY=Finger|Face|Iris (default Finger) picks what the scanner captures.
  # It uses a private scanner that asks nothing (no terminal), so it works whether
  # or not ./run.sh scanner is running.
  local mds=rpcmstest-scanner-check rc=0
  docker rm -fv "$mds" >/dev/null 2>&1 || true
  docker compose -f "$ESIGNET_COMPOSE" run -d --rm -T --no-deps --name "$mds" \
    -e RPCMS_SCANNER_ASK=0 mock-mds >/dev/null 2>&1 || {
    echo "could not start a scanner for the check: is ./run.sh esignet up?" >&2; return 1; }
  for _ in $(seq 1 30); do
    docker exec "$mds" curl -sf -X MOSIPDISC -d '{"type":"Biometric Device"}' \
      http://127.0.0.1:4501/device 2>/dev/null | grep -q deviceId && break
    sleep 1
  done
  docker run --rm --network refugee-esignet_esignet -v "$HERE/scripts:/s:ro" \
    -e MODALITY="${MODALITY:-Finger}" -e EXPECT="${EXPECT:-auto}" \
    -e SBI_URL="http://$mds:4501" \
    refugee-mocks:local python -I /s/esignet_smoke.py "$@" || rc=$?
  docker rm -fv "$mds" >/dev/null 2>&1 || true
  return "$rc"
}

reset_demo() {
  # Removes the RPCMS demo data: partners, households, submissions, and every
  # refugee programme in PBMS with its cycles and results. Keeps the registers,
  # the forms, the approval policies, Master Data and the logins.
  # Without --yes it only reports what it would remove.
  in_registry /s/reset_demo.py "$@"
}

in_registry() {
  # Run one of scripts/ inside the registry image: the extension, its
  # connectors and the database drivers are all installed there.
  local script="$1"; shift
  docker run --rm --network "$(docker inspect refugee-registry-staff-api \
      --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}')" \
    -v "$HERE/scripts:/s:ro" \
    -e REFUGEE_PROGRES_BASE_URL=http://refugee-mock-progres:8000 \
    -e REFUGEE_URSB_BASE_URL=http://refugee-mock-ursb:8000 \
    -e REFUGEE_NGO_BUREAU_BASE_URL=http://refugee-mock-ngo-bureau:8000 \
    -e PBMS_ODOO_URL=http://refugee-pbms-odoo:8069 \
    --entrypoint python3 refugee-registry-staff-api:local -W ignore "$script" "$@"
}

bulk_import() {
  # Same image and network as in_registry. `upload` additionally needs the CSV
  # itself inside the container, so its directory is mounted at /data.
  local mount=() args=("$@")
  if [ "${1:-}" = "upload" ] && [ -n "${2:-}" ]; then
    local dir file
    dir=$(cd "$(dirname "$2")" && pwd) || { echo "no such file: $2" >&2; return 2; }
    file=$(basename "$2")
    mount=(-v "$dir:/data:ro")
    shift 2
    args=(upload "/data/$file" "$@")
  fi
  docker run --rm --network "$(docker inspect refugee-registry-staff-api \
      --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}')" \
    -v "$HERE/scripts:/s:ro" ${mount[@]+"${mount[@]}"} \
    -e PYTHONWARNINGS=ignore \
    -e REFUGEE_PROGRES_BASE_URL=http://refugee-mock-progres:8000 \
    --entrypoint python3 refugee-registry-staff-api:local \
    -W ignore /s/bulk_import.py ${args[@]+"${args[@]}"}
}

assignment() {
  # Assigning registered households to a programme (partners follow). Same
  # image and network as the import CLI; it reads PBMS as well as the registry,
  # so it needs the PBMS DSN the extension's own default points at.
  docker run --rm --network "$(docker inspect refugee-registry-staff-api \
      --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}')" \
    -v "$HERE/scripts:/s:ro" \
    -e PYTHONWARNINGS=ignore \
    --entrypoint python3 refugee-registry-staff-api:local \
    -W ignore /s/assignment.py "$@"
}

UI_BUILD="$HERE/.ui-build"
NOTIFICATION_TGZ_GONE="https://github.com/OpenG2P/notifications/raw/refs/heads/develop/client/openg2p-notification-0.1.0.tgz"
NOTIFICATION_TGZ_PINNED="https://github.com/OpenG2P/notifications/raw/01c678abac3d4d8ede40e00645f1ba73246f741b/client/openg2p-notification-0.1.0.tgz"

prepare_staff_ui() {
  # The staff portal UI with the RPCMS import screens.
  #
  # The platform's UI is built from source in this stack, so the screens can be
  # real screens rather than a page bolted on beside it. refugee-registry/ui is
  # an OVERLAY: the platform UI is copied into a scratch build context and our
  # files are laid on top, so the platform checkout is never written to. Only
  # ONE upstream file is replaced (the register intake menu) - see ui/README.md.
  #
  # package.json and package-lock.json are not overlaid - only one URL in them
  # is repinned (below), the same on every build - so Docker reuses the cached
  # `npm ci` layer and only the Next build runs again.
  [ -d "$PLATFORM_DIR/ui/staff-ui" ] || {
    echo "no platform UI at $PLATFORM_DIR/ui/staff-ui" >&2; return 2; }

  echo "==> composing the build context (platform UI + RPCMS overlay)"
  rm -rf "$UI_BUILD"; mkdir -p "$UI_BUILD"
  tar -C "$PLATFORM_DIR/ui/staff-ui" --exclude=node_modules --exclude=.next \
    -cf - . | tar -C "$UI_BUILD" -xf -
  tar -C "$HERE/ui" --exclude=README.md -cf - . | tar -C "$UI_BUILD" -xf -

  # The platform pins @openg2p/notification to a file on the notifications
  # repo's develop BRANCH, which upstream deleted on 17 Nov 2026 (a97bb2f, the
  # client is now a release asset) - so `npm ci` failed with a 404 (22 Dec
  # 2026). Point the COPY at the last commit that had it, 01c678ab: the same
  # bytes, so the lockfile's sha512 still matches and nothing else changes.
  # The 1.0.0 release asset is a newer, different package. Only the build
  # context is edited; the platform checkout is not.
  sed -i "s#$NOTIFICATION_TGZ_GONE#$NOTIFICATION_TGZ_PINNED#g" \
    "$UI_BUILD/package.json" "$UI_BUILD/package-lock.json"

}

staff_ui() {
  prepare_staff_ui
  echo "==> building refugee-registry-staff-ui:local (the Next build takes a few minutes)"
  docker compose -f "$HERE/docker-compose.yaml" --profile ui build staff-ui

  # Port 3000 belongs to whichever UI is running, so the platform's own has to
  # stop. Nothing calls the UI by name; only the browser talks to it.
  echo "==> stopping the platform's own staff UI (we take port 3000)"
  docker compose -p "$PLATFORM_PROJECT" -f "$GATE" stop staff-ui >/dev/null 2>&1 || true
  docker compose -f "$HERE/docker-compose.yaml" --profile ui up -d staff-ui

  echo "==> waiting for the UI"
  for _ in $(seq 1 40); do
    [ -n "$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 http://localhost:3000/ \
            | grep -E '200|30[0-9]')" ] && break
    sleep 3
  done
  echo
  echo "  Registry UI   http://localhost:3000"
  echo "  The import screens: a register > Import households from CSV,"
  echo "  or go straight to  http://localhost:3000/en/rpcms-import"
}

demo_seed() {
  echo "==> loading the demo dataset (idempotent; never overwrites existing records)"
  in_registry /s/demo_seed.py
}

seed_admin_user() {
  # The platform's realm ships func-ft-e2e; grant the same staff roles to a
  # plain admin/admin so nobody has to remember a test account name.
  echo "==> granting staff roles to admin/admin"
  local s="$PLATFORM_DIR/functional-testing/scripts/keycloak_seed.py"
  [ -f "$s" ] || { echo "    keycloak_seed.py not found - skipped"; return 0; }
  # The script needs httpx. The platform's own venv has it (run-compose-gate.sh
  # creates it); the system python3 normally does not, and the failure was
  # swallowed below - on a new machine admin/admin silently got no roles.
  local py="$PLATFORM_DIR/functional-testing/.venv/bin/python"
  [ -x "$py" ] || py=python3
  FUNC_KEYCLOAK_BASE=http://localhost:18080 FUNC_KEYCLOAK_REALM=staff \
  FUNC_OIDC_CLIENT_ID=registry-staff-portal \
  FUNC_KEYCLOAK_ADMIN_USER=admin FUNC_KEYCLOAK_ADMIN_PASSWORD=admin \
  FUNC_OIDC_USERNAME=admin FUNC_OIDC_PASSWORD=admin \
    "$py" "$s" >/dev/null 2>&1 \
      || echo "    WARNING: admin/admin was not granted its roles - log in as func-ft-e2e / func-ft-e2e-pass"

  # Give it a human display name rather than a bare 'admin'.
  local at uid
  at=$(curl -s --max-time 10 -X POST "http://localhost:18080/realms/master/protocol/openid-connect/token" \
       -d grant_type=password -d client_id=admin-cli -d username=admin -d password=admin \
       | python3 -c 'import sys,json;print(json.load(sys.stdin).get("access_token",""))' 2>/dev/null) || return 0
  [ -n "$at" ] || return 0
  uid=$(curl -s --max-time 10 -H "Authorization: Bearer $at" \
        "http://localhost:18080/admin/realms/staff/users?username=admin&exact=true" \
        | python3 -c 'import sys,json;u=json.load(sys.stdin);print(u[0]["id"] if u else "")' 2>/dev/null)
  [ -n "$uid" ] && curl -s --max-time 10 -X PUT -H "Authorization: Bearer $at" \
      -H 'content-type: application/json' \
      "http://localhost:18080/admin/realms/staff/users/$uid" \
      -d '{"firstName":"OPM Registry","lastName":"Administrator","email":"admin@opm.example.org","emailVerified":true,"enabled":true}' >/dev/null
  return 0
}

seed_awe_callback() {
  # The platform's reference db-seed job normally creates this row. The local
  # RPCMS stack skips that job and seeds its own approval policies here.
  {
    cat <<'SQL'
CREATE TEMP TABLE rpcms_callback_config (id text, caller_service text, signing_secret text);
COPY rpcms_callback_config FROM STDIN WITH (FORMAT csv);
SQL
    docker exec refugee-registry-staff-api python3 -c '
import csv
import os
import sys

prefix = "REGISTRY_STAFF_PORTAL_API_AWE_"
fields = ("CALLBACK_SECRET_ID", "DEFAULT_CALLBACK_URL", "CALLBACK_HMAC_SECRET")
values = [os.environ.get(prefix + field, "") for field in fields]
if not all(values):
    sys.exit("Registry AWE callback configuration is incomplete")
csv.writer(sys.stdout, quoting=csv.QUOTE_ALL, lineterminator="\n").writerow(values)
' || return 1
    cat <<'SQL'
\.
INSERT INTO public.callback_secret
    (id, caller_service, secret_hash, status, rotated_at, created_at, updated_at)
SELECT id, caller_service, signing_secret, 'active', now(), now(), now()
FROM rpcms_callback_config
ON CONFLICT (id) DO NOTHING;
SQL
  } | docker exec -i "$PG" psql -U postgres -d awe -q -1 -v ON_ERROR_STOP=1 -f -
}

seed() {
  echo "==> seeding register metadata"
  # ORDER MATTERS. definitions declare the registers; sections carry the field
  # layout; the intake form is what you actually type into. Without sections
  # and a form a register exists but cannot be filled in.
  for f in g2p_register_definitions g2p_register_sections g2p_register_schemas \
           g2p_register_ui_tabs g2p_register_ui_tab_sections \
           g2p_intake_form_definitions g2p_intake_form_ui_tabs \
           g2p_intake_form_ui_tab_sections g2p_registry_languages; do
    [ -f "$MD/$f.sql" ] || continue
    docker cp "$MD/$f.sql" "$PG:/tmp/m.sql" >/dev/null
    psql_ -d "$DB" -q -v ON_ERROR_STOP=1 -f /tmp/m.sql
  done
  # The AWE policy mapping lives in the registry DB too.
  local awe_map="$MD/../awe-integration/g2p_registry_awe_policy_configurations.sql"
  if [ -f "$awe_map" ]; then
    docker cp "$awe_map" "$PG:/tmp/m.sql" >/dev/null
    psql_ -d "$DB" -q -v ON_ERROR_STOP=1 -f /tmp/m.sql
  fi

  # The approval policies themselves live in the SEPARATE `awe` database, not
  # the registry one. Seeding them into the registry DB would silently do
  # nothing and every submission would stay PENDING with no policy to route to.
  local awe_dir="$HERE/refugee-extension/src/openg2p_registry_refugee_extension/awe_meta_data"
  if [ -d "$awe_dir" ]; then
    echo "    seeding approval policies (awe database)"
    for f in "$awe_dir"/[0-9]*.sql; do
      [ -f "$f" ] || continue
      docker cp "$f" "$PG:/tmp/a.sql" >/dev/null
      psql_ -d awe -q -v ON_ERROR_STOP=1 -f /tmp/a.sql
    done
    docker exec "$PG" rm -f /tmp/a.sql
    seed_awe_callback
    psql_ -d awe -tAc "select '    policies: '||string_agg(policy_key, ', ')
                       from approval_policy where created_by='seed'"
  fi

  docker exec "$PG" rm -f /tmp/m.sql
  psql_ -d "$DB" -tAc \
    "select '    registers: '||string_agg(register_mnemonic, ', ' order by register_rank)
     from g2p_register_definitions"
}

start() {
  platform_up
  db_up
  seed_master_data
  echo "==> stopping the platform's own registry services"
  # Ours take the staff-api / partner-api network aliases; two containers on
  # one alias would round-robin between two different registries.
  docker compose -p "$PLATFORM_PROJECT" -f "$GATE" \
    stop staff-api partner-api celery-worker celery-beat >/dev/null 2>&1 || true

  echo "==> building and starting the refugee registry + mocks"
  # The platform recreates its network on every start, so containers created
  # against the old one must be recreated, not merely started.
  docker compose -f "$HERE/docker-compose.yaml" down --remove-orphans >/dev/null 2>&1 || true
  # Build SEQUENTIALLY. Building all of these at once reliably exhausts the
  # network on this machine: apt/apk and PyPI reads time out and the whole
  # image fails. One at a time is slower and always works.
  for svc in staff-api partner-api celery mock-progres; do
    echo "    building $svc"
    build_image "$HERE/docker-compose.yaml" "$svc"
  done
  pbms_up
  pbms_addon
  docker compose -f "$HERE/docker-compose.yaml" up -d

  echo "==> waiting for the staff API (it migrates on first start)"
  for _ in $(seq 1 45); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 http://localhost:18082/docs)" = "200" ] && break
    sleep 4
  done
  seed
  seed_admin_user
  # Port 3000: the RPCMS UI serves it once that image has been BUILT, and the
  # platform's own serves it otherwise. Either way the UI is restarted, because
  # it caches the staff-api address and has to pick ours up.
  #
  # DECIDE ON THE IMAGE, NOT ON WHAT IS RUNNING. `down --remove-orphans` above
  # removes our staff-ui (it is in the `ui` profile, and the `up -d` that
  # follows does not include that profile, so it never comes back by itself).
  # An earlier version of this checked for a RUNNING refugee-registry-staff-ui,
  # which at this point in start() can never be true - so every ./run.sh
  # silently handed :3000 back to the platform's stock UI and the RPCMS import
  # screens disappeared.
  if docker image inspect refugee-registry-staff-ui:local >/dev/null 2>&1; then
    echo "==> the RPCMS staff UI takes port 3000"
    docker compose -p "$PLATFORM_PROJECT" -f "$GATE" stop staff-ui >/dev/null 2>&1 || true
    docker compose -f "$HERE/docker-compose.yaml" --profile ui up -d staff-ui >/dev/null
    docker restart refugee-registry-staff-ui >/dev/null 2>&1 || true
  elif docker container inspect "${PLATFORM_PROJECT}-staff-ui-1" >/dev/null 2>&1; then
    echo "==> the platform's staff UI on port 3000 (./run.sh ui builds the RPCMS one)"
    docker compose -p "$PLATFORM_PROJECT" -f "$GATE" restart --no-deps staff-ui
  else
    staff_ui
  fi
  if ! awe_ui; then
    echo "  ! AWE Admin UI did not start. Retry with: ./run.sh awe"
  fi
  # ODK runs after the Registry and PBMS and is optional. Under `set -e`
  # a failure here used to end start() before status(), so the list of ports
  # never printed even though the registry and PBMS were up (17 Dec 2026).
  local odk_ok=1
  odk start || odk_ok=0
  if ! superset start; then
    echo "  ! Superset did not start. Retry with: ./run.sh superset"
  fi
  if ! portal_up; then
    echo "  ! Staff Portal did not start. Retry with: ./run.sh portal"
  fi
  status
  if [ "$odk_ok" = 0 ]; then
    echo
    echo "  ! ODK did not finish starting (its error is above). Everything else is up."
    echo "    Retry ODK alone with:  ./run.sh odk"
  fi
  echo
  echo "  Load the demo dataset with:  ./run.sh demo-seed"
}

awe_ui() {
  echo "==> configuring and starting the AWE Admin UI"
  python3 "$HERE/scripts/setup_awe_ui.py" || return 1
  docker compose -f "$HERE/docker-compose.yaml" up -d --no-deps awe-ui || return 1
  curl --fail --silent --show-error --retry 8 --retry-all-errors --retry-delay 1 \
    --max-time 3 http://localhost:18115/v1/awe/health >/dev/null || return 1
  echo "AWE Admin UI    http://localhost:18115/policies"
}

portal_up() {
  echo "==> configuring and starting the OpenG2P Staff Portal"
  docker compose -p "$PLATFORM_PROJECT" -f "$GATE" -f "$HERE/docker-compose.iam.yaml" \
    up -d --no-deps --wait --wait-timeout 90 iam-staff-portal-api || return 1
  python3 "$HERE/scripts/setup_staff_portal.py" "$PG" || return 1
  docker compose -f "$HERE/docker-compose.yaml" up -d --no-deps staff-portal iam-staff-ui || return 1
  curl --fail --silent --show-error --retry 8 --retry-all-errors --retry-delay 1 \
    --max-time 3 http://localhost:18116/en >/dev/null || return 1
  curl --fail --silent --show-error --retry 8 --retry-all-errors --retry-delay 1 \
    --max-time 3 http://localhost:8035/en >/dev/null || return 1
  echo "Staff Portal    http://localhost:18116/en"
  echo "IAM Admin UI    http://localhost:8035/en"
}

odk() {
  python3 "$HERE/scripts/setup_odk.py" "$1" --postgres "$PG" --redis "$PLATFORM_PROJECT-redis-1"
}

superset() {
  python3 "$HERE/scripts/setup_superset.py" "$1" --postgres "$PG"
}

run_tests() {
  # Run the suite INSIDE the registry image. The extension depends on
  # openg2p-fastapi-common 1.2.1 and openg2p-registry-core, neither of which is
  # on PyPI - they ship in the platform base image. A local virtualenv
  # therefore drifts (1.1.6 vs 1.2.1) and the imports break. The image is the
  # only faithful place to run these.
  echo "==> tests (inside refugee-registry-staff-api:local)"
  docker image inspect refugee-registry-staff-api:local >/dev/null 2>&1 \
    || docker compose -f "$HERE/docker-compose.yaml" build staff-api
  docker run --rm --entrypoint sh \
    -v "$HERE/refugee-extension:/w/refugee-extension:ro" \
    -v "$HERE/docker:/w/docker:ro" \
    -v "$HERE/helm:/w/helm:ro" \
    -v "$HERE/test:/w/test:ro" \
    -v "$HERE/scripts:/w/scripts:ro" \
    -v "$HERE/mocks:/w/mocks:ro" \
    -v "$HERE/seed:/w/seed:ro" \
    -v "$HERE/docker-compose.esignet.yaml:/w/docker-compose.esignet.yaml:ro" \
    -w /w refugee-registry-staff-api:local -c '
      pip install -q pytest pytest-asyncio >/dev/null 2>&1
      PYTHONPATH=/w/refugee-extension/src python -m pytest \
        refugee-extension/tests test -q -p no:cacheprovider'
}

status() {
  echo
  docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'refugee-|func-gate|rpcms-odk|rpcms-native-connector|rpcms-reporting' | sort | sed 's/^/  /' || true
  # WHICH UI is on :3000 is the difference between having the RPCMS import
  # screens and not having them. Say it plainly: when the platform's own UI
  # holds the port, "Import from file" offers nothing and it looks like the
  # feature was lost.
  echo
  if docker ps --format '{{.Names}}' | grep -qx refugee-registry-staff-ui; then
    echo "  :3000 serves the RPCMS staff UI - the CSV import screens are there."
  elif docker ps --format '{{.Names}}' | grep -qx func-gate-rp-staff-ui-1; then
    echo "  :3000 serves the PLATFORM's staff UI - NO RPCMS import screens."
    echo "        Run ./run.sh ui to put the RPCMS one back (about a minute)."
  else
    echo "  :3000 serves nothing - no staff UI is running."
  fi
  cat <<'URLS'

  Staff Portal   http://localhost:18116/en
  IAM Admin UI   http://localhost:8035/en
  Registry UI    http://localhost:3000      admin / admin
  Staff API      http://localhost:18082/docs
  Partner API    http://localhost:18083/docs
  AWE Admin UI   http://localhost:18115/policies
  PBMS (Odoo)    http://localhost:8069/web  admin / admin   programmes: PBMS › Programs
  PBMS staff API http://localhost:18070/docs
  ODK Central    https://localhost:18443
  ODK Connector http://localhost:8050/docs
  Superset      http://localhost:8088
  MOCK ProGres   http://localhost:18101/docs
  MOCK URSB      http://localhost:18102/docs
  MOCK NGO Bur.  http://localhost:18103/docs
  MOCK UGPass    http://localhost:18104/docs
  eSignet        http://localhost:18110      (./run.sh esignet; not started by default)
  MOCK scanner   ./run.sh scanner (in its own terminal; asks who is at it)   MOCK BIMS http://localhost:18112/docs
  Postgres       localhost:15432 (registry, master data)  localhost:15433 (PBMS)
URLS
  getent hosts keycloak >/dev/null 2>&1 || cat <<'MSG'

  ! Browser login needs one /etc/hosts line (the platform issues
    http://keycloak:8080 URLs, which only containers can resolve):

      grep -q '^127.0.0.1[[:space:]]\+keycloak$' /etc/hosts || \
        echo '127.0.0.1 keycloak' | sudo tee -a /etc/hosts
MSG
}

case "${1:-start}" in
  start)  start ;;
  prepare-ui) prepare_staff_ui ;;
  stop)   superset stop
          odk stop
          docker compose -f "$ESIGNET_COMPOSE" stop 2>/dev/null || true
          docker compose -f "$HERE/docker-compose.yaml" --profile ui --profile awe --profile portal stop
          docker compose -f "$PBMS_COMPOSE" stop
          docker compose -p "$PLATFORM_PROJECT" -f "$GATE" stop 2>/dev/null || true
          echo "stopped (data kept)" ;;
  pbms)   pbms_up; pbms_addon ;;
  odk)    odk start ;;
  awe)    awe_ui ;;
  portal) portal_up ;;
  superset) superset start ;;
  seed)   seed; seed_admin_user
          # The staff API caches register metadata (tabs, sections) in-process:
          # without a restart a changed form keeps serving the old one.
          echo "==> restarting the staff API so it serves the new metadata"
          docker restart refugee-registry-staff-api >/dev/null
          for _ in $(seq 1 45); do
            [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 http://localhost:18082/docs)" = "200" ] && break
            sleep 3
          done ;;
  seed-master-data) seed_master_data ;;
  demo-seed) demo_seed ;;
  reset-demo) shift; reset_demo "$@" ;;
  test)   run_tests ;;
  status) status ;;
  import) shift; bulk_import "$@" ;;
  assign) shift; assignment "$@" ;;
  ui)     staff_ui ;;
  esignet) esignet_up ;;
  esignet-stop) docker compose -f "$ESIGNET_COMPOSE" stop; echo "eSignet stopped (data kept)" ;;
  esignet-check) shift; esignet_check "$@" ;;
  scanner) scanner ;;
  *) echo "usage: $0 [start|stop|status|pbms|odk|awe|portal|superset|seed|seed-master-data|demo-seed|reset-demo [--yes]|test|ui|import ...|assign ...|esignet|scanner|esignet-stop|esignet-check [ID [who-is-at-the-scanner]]]" >&2; exit 1 ;;
esac
