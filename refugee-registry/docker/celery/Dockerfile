# RPCMS Registry — Celery (workers + beat) image.
#
# Thin extension of the registry-platform base image, exactly as
# farmer-registry does it. The platform base supplies the runtime, entrypoint,
# CMD and ENV defaults; this image adds ONLY the RPCMS domain package, selected
# at run time by REGISTRY_EXTENSION_MODULE.
#
# RP_VERSION pins the openg2p-registry base image tag. It MUST stay in lockstep
# with the openg2p-registry chart dependency in
# helm/openg2p-refugee-registry/Chart.yaml. Move both with
# scripts/bump-rp-version.sh; test/test_rp_pin_lockstep.py fails the build if
# they ever split.
#
# Build context = repo root (so refugee-extension/ is reachable).
ARG RP_IMAGE=openg2p/openg2p-registry-celery
ARG RP_VERSION=1.2.2-rc.700
FROM ${RP_IMAGE}:${RP_VERSION}

ENV REGISTRY_EXTENSION_MODULE=openg2p_registry_refugee_extension

COPY refugee-extension/ /app/refugee-extension/
RUN pip install --no-cache-dir /app/refugee-extension
