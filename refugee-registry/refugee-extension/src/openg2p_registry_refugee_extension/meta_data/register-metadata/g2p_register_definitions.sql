-- RPCMS register definitions.
--
-- ALL DATA IN THIS REPOSITORY IS FICTIONAL. No real refugee data, ever.
--
-- register_purpose:
--   REGISTER  a top-level register with its own intake form
--   TABLE     a child table hanging off a master register
--   CORE_TABLE  a child table implemented by the Registry platform
--
-- NOTE ON functional_id_generation_required
--   FALSE everywhere. The platform would otherwise queue an allocation against
--   the external id-generator service, which has only `individual` and
--   `household` id types configured and returns 404/IDG-003 for ours, leaving
--   every record with a TEMP-<uuid> reference. This registry assigns its own:
--   a household IS its ProGres ID, a partner is PRT-<URSB digits>. See
--   register_domain/services/intake_validation.py.
--
-- NOTE ON requires_registrant_authentication
--   RefugeeHousehold sets it TRUE. The platform's registrant-authentication
--   model is what the ProGres v4 adapter plugs into: it gives us validity days
--   and a re-auth warning window out of the box. ProGres returns ONLY yes/no +
--   reference + time, so no profile data ever enters these tables.
--
-- NOTE ON dedup_is_enabled
--   This is PERSON-RECORD deduplication (is this the same household record
--   twice?). It is NOT the cross-partner assistance duplicate check, which is
--   a UNIQUE constraint on g2p_register_assistance_ledger plus
--   DuplicateAssistanceCheckService. Do not confuse the two.

INSERT INTO "public"."g2p_register_definitions" (
  "register_id","register_mnemonic","register_subject","register_description",
  "master_register_id","register_rank","functional_id_generation_required",
  "register_purpose","program_id","program_mnemonic","register_icon","has_image",
  "dedup_is_enabled","dedup_threshold_score","completion_score_required",
  "outgest_applicable","requires_registrant_authentication",
  "registrant_authentication_validity_days","registrant_re_auth_warning_days_before"
) VALUES
-- Top-level registers ------------------------------------------------------
('b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90','RefugeeHousehold','Refugee Households',
 'Refugee households RPCMS records assistance against. ProGres ID is an identifier only.',
 NULL,1,'FALSE','REGISTER',NULL,NULL,'','FALSE','TRUE',70,'FALSE','FALSE','TRUE',365,30),

-- The subject is a LABEL, shown on screens: "Partner" since 25 Nov 2026.
-- The mnemonic NGOPartner is an identifier and does not change.
('c2a1b3d5-6e47-4f82-8b19-3d8f6e2a4b01','NGOPartner','Partners',
 'Partner organisations: statutory registration, operating permit, operating areas, compliance and MoU status.',
 NULL,2,'FALSE','REGISTER',NULL,NULL,'','FALSE','FALSE',0,'FALSE','FALSE','FALSE',730,30),

-- The shared assistance ledger --------------------------------------------
-- A top-level REGISTER, not a child table: it is shared across ALL partners
-- and ALL settlements, which is the whole point. The national duplicate rule
-- is a UNIQUE constraint on (household_progres_id, assistance_type, cycle_code).
('d3b2c4e6-7f58-4093-9c2a-4e907f3b5c12','AssistanceLedger','Assistance Ledger',
 'The single shared record of assistance delivered by any partner. RPCMS records assistance; it makes no payments.',
 NULL,3,'FALSE','REGISTER',NULL,NULL,'','FALSE','FALSE',0,'FALSE','FALSE','FALSE',730,30),

-- Blocked duplicate attempts. A child TABLE of the ledger: a referral exists
-- because an attempt collided with a ledger row. Never silently discarded.
('a6e5f719-a28b-4306-be5d-71239c6e8f45','AssistanceReferral','Assistance Referrals',
 'A blocked duplicate assistance attempt, referred for review. Detection records whether the pre-check or the database constraint caught it.',
 'd3b2c4e6-7f58-4093-9c2a-4e907f3b5c12',5,'FALSE','TABLE',NULL,NULL,NULL,'FALSE','FALSE',0,'FALSE','FALSE','FALSE',730,30),

-- Child tables of RefugeeHousehold ----------------------------------------
('e4c3d5f7-8069-41a4-ad3b-5f018a4c6d23','SelfRelianceSurvey','Self-Reliance Surveys',
 'Household self-reliance survey rounds. The index is an ILLUSTRATIVE PLACEHOLDER, not an agreed OPM measure.',
 'b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90',10,'FALSE','TABLE',NULL,NULL,NULL,'FALSE','FALSE',0,'FALSE','FALSE','FALSE',730,30),

-- PAUSED (25 Nov 2026): the ID renewal flow is out of RPCMS for now. The
-- definition stays so the model, its tables and its domain service keep their
-- by-name registration; nothing in the UI or the flow reaches it.
('f5d4e608-917a-42b5-be4c-60129b5d7e34','IdRenewalRequest','ID Renewal Requests',
 'Refugee ID expiry flags and renewal appointments. The renewal itself happens in ProGres v4, outside RPCMS.',
 'b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90',20,'FALSE','TABLE',NULL,NULL,NULL,'FALSE','FALSE',0,'FALSE','FALSE','FALSE',730,30),

-- Added at the client's request for the management demo. Per-person data
-- captured by the partner, never copied from ProGres. FICTIONAL DATA ONLY
-- until OPM and UNHCR settle consent (see models/household_member.py).
('0a7c9e21-3b4d-4f60-8e15-2d6b8f9a1c47','HouseholdMember','Household Members',
 'Members of a refugee household, listed by the registering partner. Never copied from ProGres v4.',
 'b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90',30,'FALSE','TABLE',NULL,NULL,NULL,'FALSE','FALSE',0,'FALSE','FALSE','FALSE',730,30),

('c0000000-0000-4000-8000-000000000001','Score','Computation Scores',
 'Latest Registry computation scores for a refugee household.',
 'b1f0a2c4-5d36-4e71-9a08-2c7e5d1f3a90',70,'FALSE','CORE_TABLE',NULL,NULL,NULL,'FALSE','FALSE',0,'FALSE','FALSE','FALSE',730,30)

ON CONFLICT ("register_id") DO UPDATE SET
  "register_mnemonic" = EXCLUDED."register_mnemonic",
  "register_subject" = EXCLUDED."register_subject",
  "register_description" = EXCLUDED."register_description",
  "master_register_id" = EXCLUDED."master_register_id",
  "register_rank" = EXCLUDED."register_rank",
  "functional_id_generation_required" = EXCLUDED."functional_id_generation_required",
  "register_purpose" = EXCLUDED."register_purpose",
  "register_icon" = EXCLUDED."register_icon",
  "has_image" = EXCLUDED."has_image",
  "dedup_is_enabled" = EXCLUDED."dedup_is_enabled",
  "dedup_threshold_score" = EXCLUDED."dedup_threshold_score",
  "completion_score_required" = EXCLUDED."completion_score_required",
  "outgest_applicable" = EXCLUDED."outgest_applicable",
  "requires_registrant_authentication" = EXCLUDED."requires_registrant_authentication",
  "registrant_authentication_validity_days" = EXCLUDED."registrant_authentication_validity_days",
  "registrant_re_auth_warning_days_before" = EXCLUDED."registrant_re_auth_warning_days_before";
