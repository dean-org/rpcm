-- Only the local single-operator demo falls back to admin.
\set reviewer admin
\getenv reviewer RPCMS_AWE_REVIEWER

INSERT INTO "public"."approver_rule" (
    "id","stage_id","rule_type","rule_value","kind","required","created_at","updated_at"
)
SELECT v.id, s.id, v.rule_type, json_build_object('user_id', :'reviewer'), v.kind, v.required, NOW(), NOW()
FROM (VALUES
    ('22b2c3d4-0002-4000-8000-000000000001','registry.intake_form.refugeehousehold',1,'user','approver',FALSE),
    ('22b2c3d4-0002-4000-8000-000000000002','registry.intake_form.ngopartner',1,'user','approver',FALSE),
    ('22b2c3d4-0002-4000-8000-000000000003','registry.change_request.refugeehousehold',1,'user','approver',FALSE),
    ('22b2c3d4-0002-4000-8000-000000000004','registry.change_request.ngopartner',1,'user','approver',FALSE)
) AS v(id, policy_key, stage_order, rule_type, kind, required)
INNER JOIN approval_policy p ON p.policy_key = v.policy_key AND p.version = 1
INNER JOIN approval_stage s ON s.policy_id = p.id AND s.stage_order = v.stage_order
ON CONFLICT ("id") DO NOTHING;
