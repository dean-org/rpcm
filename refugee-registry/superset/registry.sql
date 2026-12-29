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
    (SELECT count(*) FROM public.g2p_register_change_requests cr
        WHERE cr.approval_status = 'PENDING'
          AND cr.section_id = 'refugee_household_pmt_section'
          AND EXISTS (
              SELECT 1 FROM public.incoming_classified_data c
              JOIN public.data_models m ON m.data_model_id = c.data_model_id
              WHERE c.change_request_id = cr.change_request_id
                AND m.data_model_mnemonic = 'ODK_PMT_UPDATE'
          ))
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

-- Match each approval to its own score, including scores superseded in later rounds.
CREATE OR REPLACE VIEW rpcms_reporting.pmt_settlement_rounds AS
WITH rounds(code, label) AS (
    VALUES ('BASELINE', 'Baseline'), ('MIDLINE', 'Midline'), ('ENDLINE', 'Endline')
), latest AS (
    SELECT DISTINCT ON (cr.internal_record_id, r.code)
           cr.internal_record_id, r.code, cr.change_request_id
    FROM public.incoming_raw_data_payloads p
    JOIN public.incoming_classified_data c USING (ingest_id)
    JOIN public.g2p_register_change_requests cr USING (change_request_id)
    JOIN public.g2p_register_refugee_households h ON h.internal_record_id = cr.internal_record_id
    JOIN rounds r ON r.code = p.raw_data_json::jsonb #>> '{body,message,payload,survey_round}'
    WHERE cr.approval_status = 'APPROVED' AND h.record_status = 'ACTIVE'
      AND cr.section_id = 'refugee_household_pmt_section'
    ORDER BY cr.internal_record_id, r.code, cr.approved_at DESC NULLS LAST, cr.change_request_id DESC
), scores AS (
    SELECT DISTINCT ON (triggered_by_cr_id) triggered_by_cr_id, computed_score
    FROM public.g2p_register_score_history
    WHERE score_type = 'PMT_POC_V1' AND triggered_by_cr_id IS NOT NULL
    ORDER BY triggered_by_cr_id, computed_at DESC NULLS LAST, internal_record_id DESC
), households AS (
    SELECT coalesce(loc.name, nullif(btrim(h.settlement), ''), 'No settlement recorded') AS settlement,
           r.label, l.change_request_id, s.computed_score,
           count(s.computed_score) OVER (PARTITION BY h.internal_record_id) = 3 AS matched
    FROM public.g2p_register_refugee_households h
    CROSS JOIN rounds r
    LEFT JOIN rpcms_reporting.settlements loc ON loc.code = btrim(h.settlement)
    LEFT JOIN latest l ON l.internal_record_id = h.internal_record_id AND l.code = r.code
    LEFT JOIN scores s ON s.triggered_by_cr_id = l.change_request_id
    WHERE h.record_status = 'ACTIVE'
)
SELECT settlement, label AS survey_round, count(*) AS households,
       count(change_request_id) AS approved_households,
       count(computed_score) AS scored_households,
       round(100.0 * count(change_request_id) / count(*), 1) AS survey_pct,
       round(100.0 * count(computed_score) / count(*), 1) AS scored_pct,
       round(avg(computed_score)::numeric, 1) AS mean_pmt,
       count(*) FILTER (WHERE matched) AS matched_households,
       round((avg(computed_score) FILTER (WHERE matched))::numeric, 1) AS matched_mean,
       sum(computed_score) AS score_sum
FROM households
GROUP BY settlement, label
ORDER BY settlement, CASE label WHEN 'Baseline' THEN 1 WHEN 'Midline' THEN 2 ELSE 3 END;

CREATE OR REPLACE VIEW rpcms_reporting.pmt_rounds AS
SELECT r.label AS survey_round, coalesce(sum(approved_households), 0)::bigint AS approved_households,
       coalesce(sum(scored_households), 0)::bigint AS scored_households,
       round(sum(score_sum)::numeric / nullif(sum(scored_households), 0), 1) AS mean_pmt
FROM (VALUES (1, 'Baseline'), (2, 'Midline'), (3, 'Endline')) r(seq, label)
LEFT JOIN rpcms_reporting.pmt_settlement_rounds s ON s.survey_round = r.label
GROUP BY r.seq, r.label ORDER BY r.seq;
