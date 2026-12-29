#!/usr/bin/env bash
# Use libpq service definitions for access to each database.
set -euo pipefail
cd "$(dirname "$0")/../refugee-registry/superset"
: "${RPCMS_MASTER_SERVICE:?Set the Master Data libpq service name}"
: "${RPCMS_REGISTRY_SERVICE:?Set the Registry libpq service name}"
: "${RPCMS_PBMS_SERVICE:?Set the PBMS libpq service name}"
settlements=$(PGSERVICE="$RPCMS_MASTER_SERVICE" psql -XAt -v ON_ERROR_STOP=1 -c \
  "SELECT json_object_agg(level_value_id, level_value_mnemonic)
   FROM g2p_geo_level_values WHERE level_id = 'lvl-settlement'")
[[ -n $settlements ]] || { echo "Load the settlement catalogue in Master Data first." >&2; exit 1; }
grants='REVOKE ALL ON SCHEMA rpcms_reporting FROM PUBLIC;
GRANT USAGE ON SCHEMA rpcms_reporting TO rpcms_reporting;
GRANT SELECT ON ALL TABLES IN SCHEMA rpcms_reporting TO rpcms_reporting;'
PGSERVICE="$RPCMS_REGISTRY_SERVICE" psql -X -1 -v ON_ERROR_STOP=1 -v codes="$settlements" \
  -f - -f registry.sql -c "$grants" <<'SQL'
SET LOCAL rpcms.settlements = :'codes';
SQL
PGSERVICE="$RPCMS_PBMS_SERVICE" psql -X -1 -v ON_ERROR_STOP=1 -f pbms.sql -c "$grants"
