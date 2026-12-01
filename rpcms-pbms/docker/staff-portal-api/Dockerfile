# Staff API image a cluster runs. Adds registry-adapters on the PBMS base.
# REGISTRY_ADAPTERS_<REGISTER>_CONNECTOR selects db or dci per register.
# PBMS_VERSION must equal the openg2p-pbms-platform dependency version in
# helm/openg2p-pbms/Chart.yaml. Change both with scripts/bump-pbms-version.sh.
ARG PBMS_IMAGE=openg2p/openg2p-pbms-staff-api-base
ARG PBMS_VERSION=4.0.0-rc.22
FROM ${PBMS_IMAGE}:${PBMS_VERSION}

COPY extensions/registry-adapters /src/registry-adapters
RUN pip install --no-cache-dir --timeout 300 /src/registry-adapters
