-- Approval policies for the refugee registry.
--
-- These live in the AWE database (approval workflow engine), NOT the registry
-- database. A submission that is finalised is routed through the policy whose
-- key is mapped to its register in g2p_registry_awe_policy_configurations.
--
-- forbid_self_approval is FALSE on purpose: this is a demo run by one person,
-- and a policy that forbids self-approval would leave every submission stuck
-- in PENDING with nobody able to clear it. In production OPM would separate
-- the submitting officer from the approver.

INSERT INTO "public"."approval_policy" (
    "id","policy_key","version","name","description","status","artifact_type",
    "created_by","forbid_self_approval","forbid_repeat_approvers",
    "created_at","updated_at"
) VALUES
    ('a7c1e4d2-3b58-4f16-9e07-2d4c8a1b5f30','registry.intake_form.refugeehousehold',1,
     'Refugee household intake form',NULL,'active','registry.intake_form','seed','FALSE','FALSE',NOW(),NOW()),
    ('b8d2f5e3-4c69-4a27-8f18-3e5d9b2c6a41','registry.intake_form.ngopartner',1,
     'NGO partner intake form',NULL,'active','registry.intake_form','seed','FALSE','FALSE',NOW(),NOW()),
    ('c9e3a6f4-5d7a-4b38-9a29-4f6eac3d7b52','registry.change_request.refugeehousehold',1,
     'Refugee household change request',NULL,'active','registry.change_request','seed','FALSE','FALSE',NOW(),NOW()),
    ('d0f4b7a5-6e8b-4c49-8b3a-5a7fbd4e8c63','registry.change_request.ngopartner',1,
     'NGO partner change request',NULL,'active','registry.change_request','seed','FALSE','FALSE',NOW(),NOW())
ON CONFLICT ("policy_key","version") DO NOTHING;
