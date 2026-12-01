# RPCMS Registry — DB-seed image.
#
# The platform db-seed base ships the GENERIC seeding machinery (geo data,
# widgets, templates). This image clears the base image's reference-registry
# seed and lays down RPCMS's own register metadata in its place.
#
# ALL SEED DATA IS FICTIONAL. No real refugee data is present, ever.
ARG RP_VERSION=1.2.2-rc.700
FROM openg2p/openg2p-registry-db-seed:${RP_VERSION}

# Drop the base image's reference seed so only RPCMS metadata is applied.
RUN rm -rf /seed/meta_data/* /seed/seed-data/*

COPY refugee-extension/src/openg2p_registry_refugee_extension/meta_data/ /seed/meta_data/
COPY docker/db-seed/seed-data/                                       /seed/seed-data/
