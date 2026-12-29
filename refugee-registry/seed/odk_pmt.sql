-- Demo ingestion and scoring metadata. Keep existing site configuration on reruns.
-- The server installs the mapping document after the registry is provisioned.
\if :{?template_document_id}
\else
\set template_document_id ''
\endif
BEGIN;
\set pmt_round_pattern '$.body.message.payload.survey_round=>^(BASELINE|MIDLINE|ENDLINE)$'
INSERT INTO data_models (data_model_id, data_model_mnemonic, pattern_for_data_model, is_active)
VALUES (gen_random_uuid()::text, 'ODK_PMT_UPDATE', :'pmt_round_pattern', true)
ON CONFLICT (data_model_mnemonic) DO NOTHING;

SELECT data_model_id FROM data_models WHERE data_model_mnemonic = 'ODK_PMT_UPDATE' \gset
SELECT register_id FROM g2p_register_definitions WHERE register_mnemonic = 'RefugeeHousehold' \gset

INSERT INTO incoming_model_key_paths
    (key_path_id, data_model_id, key_path_for_message_id, key_path_for_sender,
     key_path_for_signature, key_path_for_signature_payload, is_list, key_path_for_list_elements)
VALUES (gen_random_uuid()::text, :'data_model_id', '$.body.header.message_id', '$.body.header.sender_id',
        '$.body.header.signature', '$.body.message.payload', false, '')
ON CONFLICT (data_model_id) DO NOTHING;

INSERT INTO incoming_model_register_semantic_patterns
    (register_semantic_pattern_id, data_model_id, register_id, pattern_for_register, key_path_for_record_identifier)
SELECT gen_random_uuid()::text, :'data_model_id', :'register_id',
       '$.body.message.payload.household_progres_id=>^.+$', '$.body.message.payload.household_progres_id'
WHERE NOT EXISTS (SELECT 1 FROM incoming_model_register_semantic_patterns
                  WHERE data_model_id = :'data_model_id' AND register_id = :'register_id');

INSERT INTO incoming_model_semantic_patterns
    (semantic_pattern_id, data_model_id, register_id, intake_form_id, section_id, pattern_for_intake_form,
     pattern_for_section, key_path_for_business_payload, raw_payload_enricher_class)
SELECT gen_random_uuid()::text, :'data_model_id', :'register_id', 'refugee_household_intake_form',
       'refugee_household_pmt_section', '$.body.message.payload.survey_round=>^$',
       :'pmt_round_pattern', '$.body.message.payload', 'OdkPmtSurveyEnricher'
WHERE NOT EXISTS (SELECT 1 FROM incoming_model_semantic_patterns WHERE data_model_id = :'data_model_id'
                  AND register_id = :'register_id' AND section_id = 'refugee_household_pmt_section');

-- Upgrade only known demo patterns. Leave custom mappings and historical records intact.
UPDATE data_models SET pattern_for_data_model = :'pmt_round_pattern'
WHERE data_model_id = :'data_model_id'
  AND pattern_for_data_model IN (
      '$.body.message.payload.survey_round=>^(BASELINE|FOLLOW_UP)$',
      '$.body.message.payload.survey_round=>^(BASELINE|MIDLINE|ENDLINE|FOLLOW_UP)$',
      '$.body.FormVersion=>^2026120801$');

UPDATE incoming_model_semantic_patterns SET pattern_for_section = :'pmt_round_pattern'
WHERE data_model_id = :'data_model_id' AND register_id = :'register_id'
  AND section_id = 'refugee_household_pmt_section' AND pattern_for_section IN (
      '$.body.message.payload.survey_round=>^(BASELINE|FOLLOW_UP)$',
      '$.body.message.payload.survey_round=>^(BASELINE|MIDLINE|ENDLINE|FOLLOW_UP)$');

INSERT INTO incoming_templates
    (template_id, register_id, data_model_id, template_document_id, jsonld_expansion_required, created_at)
SELECT gen_random_uuid()::text, :'register_id', :'data_model_id', :'template_document_id', false, now()
WHERE :'template_document_id' <> ''
ON CONFLICT (data_model_id, register_id) DO NOTHING;

INSERT INTO g2p_register_score_definitions (score_definition_id, register_mnemonic, score_type, is_enabled)
VALUES (gen_random_uuid()::text, 'RefugeeHousehold', 'PMT_POC_V1', true)
ON CONFLICT (register_mnemonic, score_type) DO NOTHING;

INSERT INTO g2p_register_score_contributing_attributes
    (contributing_attribute_id, register_mnemonic, score_type, attribute_name, attribute_computation_required,
     attribute_computation_value, attribute_weightage)
SELECT gen_random_uuid()::text, 'RefugeeHousehold', 'PMT_POC_V1', attribute, lookup IS NOT NULL, lookup::json, weight
FROM (VALUES
      ('main_food_source', '{"ASSISTANCE_ONLY":40,"OWN_PRODUCTION_PLUS_ASSISTANCE":20,"MARKET_INCOME":0}', 1),
      ('has_income_source', '{"true":0,"false":30}', 1),
      ('children_in_school', NULL, -5),
      ('savings_group_member', '{"true":0,"false":10}', 1)
) AS inputs(attribute, lookup, weight)
ON CONFLICT (register_mnemonic, score_type, attribute_name) DO NOTHING;
COMMIT;
