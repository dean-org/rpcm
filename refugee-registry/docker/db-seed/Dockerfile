ARG RP_VERSION=1.2.2-rc.700
FROM openg2p/openg2p-registry-db-seed:${RP_VERSION}

# Keep the platform callback template and replace its reference registry.
RUN rm -rf /seed/meta_data/* /seed/awe_meta_data/*.sql /seed/templates/* /seed/seed-data/* \
    && test -f /seed/awe_meta_data/40_callback_secret.sql.tpl \
    && sed -i 's/ON_ERROR_STOP=0/ON_ERROR_STOP=1/g' /seed/entrypoint.sh
# New server policies require an independent reviewer. Existing policies are preserved.
ARG RPCMS_AWE_REVIEWER=rpcms-reviewer
ENV RPCMS_AWE_REVIEWER=${RPCMS_AWE_REVIEWER}
RUN test -n "$RPCMS_AWE_REVIEWER" && test "$RPCMS_AWE_REVIEWER" != admin
COPY refugee-extension/src/openg2p_registry_refugee_extension/awe_meta_data/ /seed/awe_meta_data/
COPY refugee-extension/src/openg2p_registry_refugee_extension/meta_data/ /tmp/rpcms/
# The base entrypoint sorts SQL filenames. Match run.sh's dependency order.
RUN set -eu; n=10; \
    for table in g2p_register_definitions g2p_register_sections g2p_register_schemas \
        g2p_register_ui_tabs g2p_register_ui_tab_sections g2p_intake_form_definitions \
        g2p_intake_form_ui_tabs g2p_intake_form_ui_tab_sections g2p_registry_languages; do \
        mv "/tmp/rpcms/register-metadata/$table.sql" "/seed/meta_data/${n}_$table.sql"; \
        n=$((n+1)); \
    done; \
    mv /tmp/rpcms/awe-integration/*.sql /seed/meta_data/; \
    test -z "$(find /tmp/rpcms -name '*.sql')"
COPY seed/odk_pmt.sql /seed/meta_data/zz_odk_pmt.sql
