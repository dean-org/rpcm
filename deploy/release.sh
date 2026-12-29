#!/usr/bin/env bash
# Run from a clean checkout. The apply and reporting commands deploy to the specified cluster.
set -euo pipefail
cd "$(dirname "$0")/.."
mode=${1:-check}
case "$mode" in
  check|build|apply|reporting) ;;
  *) echo "Usage: $0 check|build|apply|reporting" >&2; exit 2 ;;
esac
: "${RPCMS_DOMAIN:?Set the shared DNS suffix, e.g. uat.example.org}"
: "${RPCMS_NAMESPACE:?Set the namespace containing OpenG2P Commons}"
: "${RPCMS_REPOSITORY:?Set the image registry host and project, e.g. images.example.org/team}"
: "${RPCMS_TAG:?Set an immutable build tag}"
[[ $RPCMS_DOMAIN =~ ^[a-z0-9.-]+$ && $RPCMS_REPOSITORY =~ ^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+$ && $RPCMS_TAG =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] || exit 2
[[ $RPCMS_TAG != latest && $RPCMS_TAG != develop ]] || exit 2
registry=refugee-registry/helm/openg2p-refugee-registry
pbms=rpcms-pbms/helm/openg2p-pbms
connector=deploy/registry-connector-1.0.0.tgz
images=()
build_image() {
  local context=$1 component=$2 name=$3
  local image="$RPCMS_REPOSITORY/$name:$RPCMS_TAG"
  shift 3
  docker build "$@" -f "$context/docker/$component/Dockerfile" -t "$image" "$context"
  images+=("$image")
}
if [[ $mode == build ]]; then
  bash refugee-registry/run.sh prepare-ui
  docker build -t "$RPCMS_REPOSITORY/rpcms-staff-ui:$RPCMS_TAG" refugee-registry/.ui-build
  images+=("$RPCMS_REPOSITORY/rpcms-staff-ui:$RPCMS_TAG")
  for component in staff-api partner-api celery; do
    build_image refugee-registry "$component" "rpcms-$component"
  done
  build_image refugee-registry db-seed rpcms-db-seed --build-arg "RPCMS_AWE_REVIEWER=${RPCMS_AWE_REVIEWER:-rpcms-reviewer}"
  for component in odoo celery staff-portal-api; do
    build_image rpcms-pbms "$component" "pbms-$component"
  done
  docker build -t "$RPCMS_REPOSITORY/rpcms-reporting:$RPCMS_TAG" refugee-registry/superset
  images+=("$RPCMS_REPOSITORY/rpcms-reporting:$RPCMS_TAG")
  printf 'Built locally. Publish through CI: %s\n' "${images[@]}"
  exit
fi
helm repo add openg2p https://openg2p.github.io/openg2p-helm
helm repo update openg2p
helm dependency build --skip-refresh "$registry"
helm dependency build --skip-refresh "$pbms"
helm pull openg2p/registry-connector --version 1.0.0 --destination deploy

common=(--namespace "$RPCMS_NAMESPACE" --set-string "global.rpcmsDomain=$RPCMS_DOMAIN")
registry_args=(-f deploy/registry.yaml)
pbms_args=(-f deploy/pbms.yaml)
for pair in staffUi:staff-ui staffApi:staff-api partnerApi:partner-api celeryWorker:celery celeryBeat:celery dbSeed:db-seed; do
  registry_args+=(--set-string "registry.${pair%:*}.image.repository=$RPCMS_REPOSITORY/rpcms-${pair#*:},registry.${pair%:*}.image.tag=$RPCMS_TAG")
done
pbms_args+=(--set-string "pbms.odoo.image.registry=${RPCMS_REPOSITORY%%/*},pbms.odoo.image.repository=${RPCMS_REPOSITORY#*/}/pbms-odoo,pbms.odoo.image.tag=$RPCMS_TAG")
for pair in celeryWorkers:celery beatProducers:celery staffPortalApi:staff-portal-api; do
  pbms_args+=(--set-string "pbms.${pair%:*}.image.repository=$RPCMS_REPOSITORY/pbms-${pair#*:},pbms.${pair%:*}.image.tag=$RPCMS_TAG")
done
release() {
  local action=$1 name=$2 chart=$3
  shift 3
  if [[ -f deploy/site/$name.yaml ]]; then
    set -- "$@" -f "deploy/site/$name.yaml"
  fi
  if [[ $action == check ]]; then
    helm lint "$chart" "${common[@]}" "$@"
    helm template "$name" "$chart" "${common[@]}" "$@" | python3 deploy/check.py "$name"
  else
    helm upgrade --install "$name" "$chart" "${common[@]}" "$@" --kube-context "$RPCMS_CONTEXT" --wait --wait-for-jobs --timeout 15m
  fi
}
stack() {
  release "$1" refugee-registry "$registry" "${registry_args[@]}"
  release "$1" pbms "$pbms" "${pbms_args[@]}"
  release "$1" connector "$connector" -f deploy/connector.yaml
}
reporting() {
  release "$1" rpcms-reporting deploy/reporting --set-string "image=$RPCMS_REPOSITORY/rpcms-reporting:$RPCMS_TAG"
}
stack check
reporting check
if [[ $mode == reporting ]]; then
  : "${RPCMS_CONTEXT:?Set an explicit kubectl context}"
  reporting apply
fi
if [[ $mode == apply ]]; then
  : "${RPCMS_CONTEXT:?Set an explicit kubectl context}"
  kubectl --context "$RPCMS_CONTEXT" -n "$RPCMS_NAMESPACE" get secret rpcms-connections -o json |
    python3 -c 'import json,sys; d=json.load(sys.stdin)["data"]; sys.exit(0 if d.get("registry-dsn") and d.get("pbms-dsn") else "Missing RPCMS database DSNs")'
  stack apply
fi
