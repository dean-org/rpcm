CREATE SCHEMA IF NOT EXISTS rpcms_reporting;

CREATE TABLE IF NOT EXISTS rpcms_reporting.settlements (code text PRIMARY KEY, name text);
DELETE FROM rpcms_reporting.settlements;
INSERT INTO rpcms_reporting.settlements
SELECT key, value FROM json_each_text(current_setting('rpcms.settlements')::json);

DROP VIEW IF EXISTS rpcms_reporting.assistance_by_partner, rpcms_reporting.assistance_by_settlement;
DROP VIEW IF EXISTS rpcms_reporting.registry_overview;
CREATE VIEW rpcms_reporting.registry_overview AS
SELECT
    (SELECT count(*) FROM public.g2p_register_refugee_households
        WHERE record_status = 'ACTIVE') AS active_households,
    (SELECT count(*) FROM public.g2p_register_ngo_partners
        WHERE record_status = 'ACTIVE' AND compliance_status = 'COMPLIANT'
          AND validation_status = 'VALIDATED') AS verified_partners,
    (SELECT count(*) FROM public.g2p_register_refugee_households
        WHERE record_status = 'ACTIVE' AND pmt_surveyed_on IS NOT NULL) AS surveyed_households,
    (SELECT count(*) FROM public.g2p_register_change_requests
        WHERE source_partner_id = 'rpcms-odk-pmt-test' AND approval_status = 'PENDING')
        AS pending_pmt_updates;

CREATE OR REPLACE VIEW rpcms_reporting.pmt_by_settlement AS
WITH latest_score AS (
    SELECT DISTINCT ON (link_internal_record_id) link_internal_record_id, computed_score
    FROM public.g2p_register_scores
    WHERE score_type = 'PMT_POC_V1'
    ORDER BY link_internal_record_id, computed_at DESC NULLS LAST, internal_record_id DESC
)
SELECT coalesce(loc.name, nullif(btrim(h.settlement), ''), 'No settlement recorded') AS settlement,
       count(*) AS active_households,
       count(h.pmt_surveyed_on) AS households_with_approved_survey,
       count(s.computed_score) AS households_with_score,
       round(100.0 * count(s.computed_score) / count(*), 1) AS pmt_score_coverage_pct,
       round(avg(s.computed_score)::numeric, 1) AS average_latest_pmt_score
FROM public.g2p_register_refugee_households AS h
LEFT JOIN rpcms_reporting.settlements loc ON loc.code = btrim(h.settlement)
LEFT JOIN latest_score AS s ON s.link_internal_record_id = h.internal_record_id
WHERE h.record_status = 'ACTIVE'
GROUP BY 1;
