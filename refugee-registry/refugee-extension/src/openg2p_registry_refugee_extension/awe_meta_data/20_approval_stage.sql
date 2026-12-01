-- One approval stage per policy.
--
-- farmer-registry uses two stages (two different officers). This registry uses
-- ONE, because the demo is driven by a single operator; a second stage would
-- leave every submission waiting for a person who does not exist.
-- mode 'all' means every approver rule on the stage must approve.

INSERT INTO "public"."approval_stage" (
    "id","policy_id","stage_order","name","mode","mode_value","sla_hours",
    "parallel_group","skip_if","on_empty","on_breach","escalation_rules_json",
    "created_at","updated_at"
)
SELECT v.id, p.id, v.stage_order, v.name, v.mode,
       CAST(NULL AS integer), CAST(NULL AS integer), CAST(NULL AS integer),
       'null', 'block', CAST(NULL AS integer), 'null',
       NOW(), NOW()
FROM (VALUES
    ('11a1b2c3-0001-4000-8000-000000000001','registry.intake_form.refugeehousehold',1,'OPM review','all'),
    ('11a1b2c3-0001-4000-8000-000000000002','registry.intake_form.ngopartner',1,'OPM review','all'),
    ('11a1b2c3-0001-4000-8000-000000000003','registry.change_request.refugeehousehold',1,'OPM review','all'),
    ('11a1b2c3-0001-4000-8000-000000000004','registry.change_request.ngopartner',1,'OPM review','all')
) AS v(id, policy_key, stage_order, name, mode)
INNER JOIN approval_policy p ON p.policy_key = v.policy_key AND p.version = 1
ON CONFLICT ("id") DO NOTHING;
