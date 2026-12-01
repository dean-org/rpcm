#!/usr/bin/env bash
# One-time setup after cloning. Safe to run again: it only adds what is missing.
#
#   ./setup.sh           check this machine, fetch the OpenG2P platform
#   ./setup.sh --refs    also fetch the read-only upstream sources into refs/
#   ./setup.sh --check   only check this machine, change nothing
#
# It never touches Docker containers, volumes or data. To start the system
# afterwards: cd refugee-registry && ./run.sh          (guide: docs/SETUP.md)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Pinned in docs/PINS.md. Moving a pin means changing it in both places.
PLATFORM_SHA=1c042e2f63dea3846c5c0afbee57d50302c9219e
PBMS_SHA=032d6d7c961f73da2b4cac3589cd612c6d867cfd
CONNECTORS_SHA=7449cbfac3239083c7f6e285cbc9e7b8b2c9bba5
PLATFORM_DIR="$ROOT/dev/ref-stack/registry-platform"
GATE="functional-testing/docker/docker-compose.gate.yaml"
PATCH="$ROOT/patches/registry-platform-keycloak-8080.patch"
PORTS="3000 8080 15432 15433 18069 18070 18080 18081 18082 18083 18090 18091 18092 18093 18101 18102 18103 18104"

MODE=setup
case "${1:-}" in
  "") ;;
  --refs) MODE=refs ;;
  --check) MODE=check ;;
  *) echo "usage: $0 [--refs|--check]" >&2; exit 2 ;;
esac

problems=0
ok()   { printf '  ok    %s\n' "$*"; }
warn() { printf '  WARN  %s\n' "$*"; }
bad()  { printf '  MISS  %s\n' "$*"; problems=$((problems + 1)); }

check_machine() {
  echo "==> checking this machine"
  local c
  for c in git curl python3 docker tar; do
    if command -v "$c" >/dev/null 2>&1; then ok "$c"; else bad "$c is not installed"; fi
  done

  if command -v python3 >/dev/null 2>&1; then
    # A real venv, not `import venv`: on Debian and Ubuntu the module imports
    # but creating one fails until the python3-venv package is installed.
    local t; t="$(mktemp -d)"
    if python3 -m venv "$t/v" >/dev/null 2>&1; then ok "python3 can create a venv"
    else bad "python3 cannot create a venv (Debian/Ubuntu: sudo apt install python3-venv)"; fi
    rm -rf "$t"
  fi

  if command -v docker >/dev/null 2>&1; then
    if docker compose version >/dev/null 2>&1; then ok "docker compose v2"
    else bad "docker compose v2 is missing (the old docker-compose will not do)"; fi
    if docker info >/dev/null 2>&1; then ok "docker daemon reachable without sudo"
    else bad "cannot talk to Docker: start it, or add yourself to the 'docker' group and log in again"; fi
  fi

  case "$(uname -m)" in
    x86_64|amd64) ok "CPU is amd64" ;;
    *) warn "CPU is $(uname -m): the OpenG2P images are amd64 only and will be emulated (slow, not tested)" ;;
  esac

  local free_gb
  free_gb=$(df -Pk "$ROOT" | awk 'NR==2 {printf "%d", $4/1048576}')
  if [ "$free_gb" -ge 30 ]; then ok "${free_gb} GB disk free"
  else warn "${free_gb} GB disk free where this project is: a first run needs about 30 GB"; fi
  if [ -r /proc/meminfo ]; then
    local ram_gb
    ram_gb=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo)
    if [ "$ram_gb" -ge 15 ]; then ok "${ram_gb} GB RAM"
    else warn "${ram_gb} GB RAM: the stack alone uses about 7 GB, 16 GB is recommended"; fi
  fi

  # Ports only matter before the stack exists; once it runs, it holds them.
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -qE '^(refugee-|func-gate-rp-)'; then
    ok "RPCMS is already running, port check skipped"
  elif command -v python3 >/dev/null 2>&1; then
    local busy
    busy=$(python3 - $PORTS <<'PY'
import socket, sys
busy = []
for p in sys.argv[1:]:
    s = socket.socket()
    s.settimeout(0.3)
    if s.connect_ex(("127.0.0.1", int(p))) == 0:
        busy.append(p)
    s.close()
print(" ".join(busy))
PY
)
    if [ -z "$busy" ]; then ok "all ports free"
    else bad "ports already in use: $busy (stop whatever holds them)"; fi
  fi

  if grep -qE '^[^#]*[[:space:]]keycloak([[:space:]]|$)' /etc/hosts 2>/dev/null; then
    ok "/etc/hosts has keycloak"
  else
    warn "/etc/hosts has no 'keycloak' entry, so browser login will fail. Add it once:"
    echo  "          echo '127.0.0.1 keycloak' | sudo tee -a /etc/hosts"
  fi
}

fetch() {  # fetch <dir> <repo> <sha>: a shallow checkout of exactly that commit
  local dir="$1" repo="$2" sha="$3"
  if [ -e "$dir/.git" ]; then
    local head; head=$(git -C "$dir" rev-parse HEAD 2>/dev/null || echo none)
    if [ "$head" = "$sha" ]; then ok "${dir#"$ROOT"/} at ${sha:0:7}"
    else
      echo "  ${dir#"$ROOT"/} is at ${head:0:7}, expected ${sha:0:7}." >&2
      echo "  Left as it is. Move it away and run this again to get the pinned one." >&2
      exit 1
    fi
    return
  fi
  if [ -e "$dir" ] && [ -n "$(ls -A "$dir" 2>/dev/null)" ]; then
    echo "  ${dir#"$ROOT"/} exists but is not a git checkout. Move it away and run this again." >&2
    exit 1
  fi
  echo "  fetching $repo at ${sha:0:7}"
  mkdir -p "$(dirname "$dir")"
  # Build it beside the target, so an interrupted download never looks finished.
  local tmp="$dir.partial"
  rm -rf "$tmp"
  git init -q "$tmp"
  git -C "$tmp" config core.autocrlf false
  git -C "$tmp" remote add origin "https://github.com/OpenG2P/$repo.git"
  git -C "$tmp" fetch -q --depth 1 origin "$sha"
  git -C "$tmp" checkout -q --detach FETCH_HEAD
  rm -rf "$dir"; mv "$tmp" "$dir"
  ok "${dir#"$ROOT"/} at ${sha:0:7}"
}

patch_platform() {
  # The one change RPCMS needs in the platform: publish Keycloak on :8080 too.
  if grep -q '"8080:8080"' "$PLATFORM_DIR/$GATE"; then
    ok "platform already publishes Keycloak on 8080"
  else
    git -C "$PLATFORM_DIR" apply "$PATCH"
    ok "platform patched: Keycloak on 8080"
  fi
}

check_machine
if [ "$problems" -gt 0 ]; then
  echo
  echo "$problems problem(s) above must be fixed first. See docs/SETUP.md." >&2
  exit 1
fi
[ "$MODE" = check ] && { echo; echo "This machine is ready."; exit 0; }

echo "==> OpenG2P platform (needed to run)"
fetch "$PLATFORM_DIR" registry-platform "$PLATFORM_SHA"
patch_platform

if [ "$MODE" = refs ]; then
  echo "==> upstream sources (reference only, read-only)"
  fetch "$ROOT/refs/registry-platform" registry-platform "$PLATFORM_SHA"
  fetch "$ROOT/refs/pbms" pbms "$PBMS_SHA"
  fetch "$ROOT/refs/pbms-connectors" pbms-connectors "$CONNECTORS_SHA"
fi

cat <<'MSG'

Setup done. Next:

  cd refugee-registry
  ./run.sh              start everything (the first run downloads and builds a lot)
  ./run.sh ui           build the RPCMS screens for the registry UI (first time only)
  ./run.sh demo-seed    load the fictional demo data
MSG
