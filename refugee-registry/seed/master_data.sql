-- RPCMS Master Data: locations and code lists.
--
-- Hand-maintained. Codes follow <region>-<district>-<settlement>-<zone>.
--
-- Location hierarchy: Region > District > Settlement > Zone/Block.
--   level_value_id        the CODE the registry and PBMS store, e.g. UG-WN-YUM-BDB
--   level_value_mnemonic  the NAME every screen shows, e.g. Bidibidi
-- Screens show names and store codes, so renaming a place never splits it.
--
-- IDEMPOTENT: safe to run any number of times (upserts on primary keys).
-- Place names are real Ugandan settlements; every PERSON and ORGANISATION in
-- this demo is fictional.
--
--   ./run.sh seed-master-data

BEGIN;

-- An earlier RPCMS seed used district as the root level (lvl-district ...).
-- Two roots would make the dropdown chain ambiguous, so those rows - and only
-- those, by their own ids - are removed first.
DELETE FROM g2p_geo_level_values WHERE level_value_id LIKE 'geo-%';
DELETE FROM g2p_geo_levels WHERE level_id = 'lvl-village';
UPDATE g2p_geo_levels SET parent_level_id = NULL WHERE level_id = 'lvl-district';

INSERT INTO g2p_geo_levels (level_id, level_mnemonic, parent_level_id) VALUES
  ('lvl-region',     'region',     NULL),
  ('lvl-district',   'district',   'lvl-region'),
  ('lvl-settlement', 'settlement', 'lvl-district'),
  ('lvl-zone',       'zone',       'lvl-settlement')
ON CONFLICT (level_id) DO UPDATE SET
  level_mnemonic  = EXCLUDED.level_mnemonic,
  parent_level_id = EXCLUDED.parent_level_id;

INSERT INTO g2p_geo_level_values
  (level_value_id, level_id, level_value_mnemonic, parent_level_value_id) VALUES
  ('UG-WN', 'lvl-region', 'West Nile', NULL),
  ('UG-WN-YUM', 'lvl-district', 'Yumbe', 'UG-WN'),
  ('UG-WN-YUM-BDB', 'lvl-settlement', 'Bidibidi', 'UG-WN-YUM'),
  ('UG-WN-YUM-BDB-Z1', 'lvl-zone', 'Zone 1', 'UG-WN-YUM-BDB'),
  ('UG-WN-YUM-BDB-Z2', 'lvl-zone', 'Zone 2', 'UG-WN-YUM-BDB'),
  ('UG-WN-YUM-BDB-Z3', 'lvl-zone', 'Zone 3', 'UG-WN-YUM-BDB'),
  ('UG-WN-YUM-BDB-Z4', 'lvl-zone', 'Zone 4', 'UG-WN-YUM-BDB'),
  ('UG-WN-YUM-BDB-Z5', 'lvl-zone', 'Zone 5', 'UG-WN-YUM-BDB'),
  ('UG-WN-ADJ', 'lvl-district', 'Adjumani', 'UG-WN'),
  ('UG-WN-ADJ-PAG', 'lvl-settlement', 'Pagirinya', 'UG-WN-ADJ'),
  ('UG-WN-ADJ-PAG-BA', 'lvl-zone', 'Block A', 'UG-WN-ADJ-PAG'),
  ('UG-WN-ADJ-PAG-BB', 'lvl-zone', 'Block B', 'UG-WN-ADJ-PAG'),
  ('UG-WN-ADJ-NYU', 'lvl-settlement', 'Nyumanzi', 'UG-WN-ADJ'),
  ('UG-WN-ADJ-NYU-BA', 'lvl-zone', 'Block A', 'UG-WN-ADJ-NYU'),
  ('UG-WN-ADJ-NYU-BB', 'lvl-zone', 'Block B', 'UG-WN-ADJ-NYU'),
  ('UG-WN-ADJ-NYU-BC', 'lvl-zone', 'Block C', 'UG-WN-ADJ-NYU'),
  ('UG-WN-KOB', 'lvl-district', 'Koboko', 'UG-WN'),
  ('UG-WN-KOB-LBR', 'lvl-settlement', 'Lobule', 'UG-WN-KOB'),
  ('UG-WN-KOB-LBR-Z1', 'lvl-zone', 'Zone 1', 'UG-WN-KOB-LBR'),
  ('UG-WN-KOB-LBR-Z2', 'lvl-zone', 'Zone 2', 'UG-WN-KOB-LBR'),
  ('UG-SW', 'lvl-region', 'South Western', NULL),
  ('UG-SW-ISI', 'lvl-district', 'Isingiro', 'UG-SW'),
  ('UG-SW-ISI-NKV', 'lvl-settlement', 'Nakivale', 'UG-SW-ISI'),
  ('UG-SW-ISI-NKV-BASE', 'lvl-zone', 'Base Camp', 'UG-SW-ISI-NKV'),
  ('UG-SW-ISI-NKV-JURU', 'lvl-zone', 'Juru', 'UG-SW-ISI-NKV'),
  ('UG-SW-ISI-NKV-RUBO', 'lvl-zone', 'Rubondo', 'UG-SW-ISI-NKV'),
  ('UG-SW-KYE', 'lvl-district', 'Kyegegwa', 'UG-SW'),
  ('UG-SW-KYE-KYK', 'lvl-settlement', 'Kyaka II', 'UG-SW-KYE'),
  ('UG-SW-KYE-KYK-Z1', 'lvl-zone', 'Zone 1', 'UG-SW-KYE-KYK'),
  ('UG-SW-KYE-KYK-Z2', 'lvl-zone', 'Zone 2', 'UG-SW-KYE-KYK')
ON CONFLICT (level_value_id) DO UPDATE SET
  level_id              = EXCLUDED.level_id,
  level_value_mnemonic  = EXCLUDED.level_value_mnemonic,
  parent_level_value_id = EXCLUDED.parent_level_value_id;

INSERT INTO g2p_attributes (attribute_id, attribute_code, attribute_display, is_hierarchical) VALUES
  ('ASSISTANCE_TYPE', 'ASSISTANCE_TYPE', 'Assistance Type', FALSE),
  ('SECTOR',          'SECTOR',          'Sector',          FALSE)
ON CONFLICT (attribute_id) DO UPDATE SET
  attribute_code    = EXCLUDED.attribute_code,
  attribute_display = EXCLUDED.attribute_display,
  is_hierarchical   = EXCLUDED.is_hierarchical;

-- The national assistance-type vocabulary. It is also a programme's BENEFIT
-- TYPE, and two thirds of the ledger's duplicate key.
INSERT INTO g2p_attribute_values
  (value_id, attribute_id, value_code, value_display, parent_value_id, sort_order) VALUES
  ('at-cash-for-food',     'ASSISTANCE_TYPE', 'CASH_FOR_FOOD',     'Cash for Food',          NULL, 1),
  ('at-food-in-kind',      'ASSISTANCE_TYPE', 'FOOD_IN_KIND',      'Food (in kind)',         NULL, 2),
  ('at-nfi-kit',           'ASSISTANCE_TYPE', 'NFI_KIT',           'Non-Food Items Kit',     NULL, 3),
  ('at-shelter-support',   'ASSISTANCE_TYPE', 'SHELTER_SUPPORT',   'Shelter Support',        NULL, 4),
  ('at-livelihood-input',  'ASSISTANCE_TYPE', 'LIVELIHOOD_INPUT',  'Livelihood Input',       NULL, 5),
  ('at-education-support', 'ASSISTANCE_TYPE', 'EDUCATION_SUPPORT', 'Education Support',      NULL, 6),
  ('at-wash-support',      'ASSISTANCE_TYPE', 'WASH_SUPPORT',      'WASH Support',           NULL, 7),
  ('at-elderly-support',   'ASSISTANCE_TYPE', 'ELDERLY_SUPPORT',   'Elderly Support (Pension)', NULL, 8),
  ('sec-food-security',    'SECTOR',          'FOOD_SECURITY',     'Food Security',          NULL, 1),
  ('sec-livelihoods',      'SECTOR',          'LIVELIHOODS',       'Livelihoods',            NULL, 2),
  ('sec-wash',             'SECTOR',          'WASH',              'Water, Sanitation and Hygiene', NULL, 3),
  ('sec-education',        'SECTOR',          'EDUCATION',         'Education',              NULL, 4),
  ('sec-protection',       'SECTOR',          'PROTECTION',        'Protection',             NULL, 5)
ON CONFLICT (value_id, attribute_id) DO UPDATE SET
  value_code    = EXCLUDED.value_code,
  value_display = EXCLUDED.value_display,
  sort_order    = EXCLUDED.sort_order;

COMMIT;
