#!/usr/bin/env bash
# Move the openg2p-registry pin in BOTH places at once.
#
#   ARG RP_VERSION in every docker/*/Dockerfile
#   the openg2p-registry dependency version in helm/openg2p-refugee-registry/Chart.yaml
#
# They must never drift (test/test_rp_pin_lockstep.py enforces this).
#
# Usage:
#   scripts/bump-rp-version.sh            show the current pin, change nothing
#   scripts/bump-rp-version.sh -n <ver>   dry run: show what would change
#   scripts/bump-rp-version.sh <version>  apply, after verifying it is published
#
# Modelled on farmer-registry/scripts/bump-rp-version.sh. Like that script,
# this one REFUSES a version that is not present in BOTH the Helm index and
# Docker Hub, so an unpublished pin can never be committed.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CHART="${ROOT}/helm/openg2p-refugee-registry/Chart.yaml"
HELM_INDEX="https://openg2p.github.io/openg2p-helm/index.yaml"
IMAGES=(
  openg2p-registry-staff-api
  openg2p-registry-partner-api
  openg2p-registry-celery
  openg2p-registry-db-seed
)

current_pin() {
  grep -m1 -oP '^\s*ARG RP_VERSION=\K\S+' "${ROOT}/docker/staff-api/Dockerfile"
}

DRY_RUN=0
if [ "${1:-}" = "-n" ]; then DRY_RUN=1; shift; fi

NEW="${1:-}"
if [ -z "${NEW}" ]; then
  echo "current pin: $(current_pin)"
  echo "usage: $0 [-n] <version>"
  exit 0
fi

echo "verifying ${NEW} is published..."

if ! curl -fsSL "${HELM_INDEX}" | grep -q "version: ${NEW}\$"; then
  echo "ERROR: chart openg2p-registry ${NEW} is not in the Helm index." >&2
  exit 1
fi
echo "  helm index  : openg2p-registry ${NEW} OK"

for img in "${IMAGES[@]}"; do
  code=$(curl -s -o /dev/null -w '%{http_code}' \
    "https://hub.docker.com/v2/repositories/openg2p/${img}/tags/${NEW}")
  if [ "${code}" != "200" ]; then
    echo "ERROR: image openg2p/${img}:${NEW} not found on Docker Hub (HTTP ${code})." >&2
    exit 1
  fi
  echo "  docker hub  : openg2p/${img}:${NEW} OK"
done

OLD="$(current_pin)"
echo
echo "openg2p-registry pin: ${OLD} -> ${NEW}"

if [ "${DRY_RUN}" = "1" ]; then
  echo "(dry run — nothing written)"
  exit 0
fi

for f in "${ROOT}"/docker/*/Dockerfile; do
  sed -i -E "s|^(ARG RP_VERSION=).*|\1${NEW}|" "$f"
  echo "  updated $(basename "$(dirname "$f")")/Dockerfile"
done

python3 - "$CHART" "$NEW" <<'PY'
import re, sys
path, new = sys.argv[1], sys.argv[2]
text = open(path).read()
text = re.sub(
    r"(-\s*name:\s*openg2p-registry\b.*?version:\s*)(\S+)",
    lambda m: m.group(1) + new,
    text,
    flags=re.S,
)
open(path, "w").write(text)
print("  updated helm/openg2p-refugee-registry/Chart.yaml")
PY

echo
echo "now run: python -m pytest test/test_rp_pin_lockstep.py"
