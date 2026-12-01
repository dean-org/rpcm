-- Who may approve.
--
-- `admin` is the account the demo logs in with. Combined with
-- forbid_self_approval = FALSE, that lets one person submit and then approve,
-- which is what makes the flow demonstrable end to end.
--
-- OPEN QUESTION for OPM: who really approves a partner registration, and who
-- approves a flagged duplicate? Those are different people with different
-- authority, and the answer changes these rules.

INSERT INTO "public"."approver_rule" (
    "id","stage_id","rule_type","rule_value","kind","required","created_at","updated_at"
)
SELECT v.id, s.id, v.rule_type, v.rule_value::json, v.kind, v.required, NOW(), NOW()
FROM (VALUES
    ('22b2c3d4-0002-4000-8000-000000000001','registry.intake_form.refugeehousehold',1,'user','{"user_id": "admin"}','approver',FALSE),
    ('22b2c3d4-0002-4000-8000-000000000002','registry.intake_form.ngopartner',1,'user','{"user_id": "admin"}','approver',FALSE),
    ('22b2c3d4-0002-4000-8000-000000000003','registry.change_request.refugeehousehold',1,'user','{"user_id": "admin"}','approver',FALSE),
    ('22b2c3d4-0002-4000-8000-000000000004','registry.change_request.ngopartner',1,'user','{"user_id": "admin"}','approver',FALSE)
) AS v(id, policy_key, stage_order, rule_type, rule_value, kind, required)
INNER JOIN approval_policy p ON p.policy_key = v.policy_key AND p.version = 1
INNER JOIN approval_stage s ON s.policy_id = p.id AND s.stage_order = v.stage_order
ON CONFLICT ("id") DO NOTHING;
