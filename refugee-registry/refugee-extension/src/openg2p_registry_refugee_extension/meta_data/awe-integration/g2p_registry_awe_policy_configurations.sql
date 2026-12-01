-- Which approval policy applies to which register / intake form.
--
-- This is the link between the registry database and the AWE database: the
-- policy_key here must match a policy seeded by awe_meta_data/10_approval_policy.sql.
-- Without a row here, finalising a submission has no policy to route through.

INSERT INTO "public"."g2p_registry_awe_policy_configurations" (
    "awe_policy_config_id","policy_scope","register_id","intake_form_id",
    "section_id","policy_type","policy_key","context_field_names"
) VALUES
    -- Refugee household
    ('33c3d4e5-0003-4000-8000-000000000001','INTAKE_FORM',
     'b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90','refugee_household_intake_form','',
     'registry.intake_form','registry.intake_form.refugeehousehold','null'),
    ('33c3d4e5-0003-4000-8000-000000000002','REGISTER',
     'b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90','','',
     'registry.change_request','registry.change_request.refugeehousehold','null'),
    -- NGO partner
    ('33c3d4e5-0003-4000-8000-000000000003','INTAKE_FORM',
     'c2a1b3d5-6e47-4f82-8b19-3d8f6e2a4b01','refugee_ngo_partner_intake','',
     'registry.intake_form','registry.intake_form.ngopartner','null'),
    ('33c3d4e5-0003-4000-8000-000000000004','REGISTER',
     'c2a1b3d5-6e47-4f82-8b19-3d8f6e2a4b01','','',
     'registry.change_request','registry.change_request.ngopartner','null')
ON CONFLICT ("awe_policy_config_id") DO NOTHING;
