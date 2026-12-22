CREATE SCHEMA IF NOT EXISTS rpcms_reporting;

CREATE OR REPLACE VIEW rpcms_reporting.programme_entitlements AS
SELECT p.program_mnemonic AS programme, p.program_status AS programme_status,
       coalesce(e.state, 'No entitlements') AS entitlement_status,
       count(e.id) AS entitlements,
       count(DISTINCT e.household_ref) AS households,
       coalesce(sum(e.amount), 0) AS entitlement_amount
FROM public.g2p_program_definition AS p
LEFT JOIN public.g2p_refugee_entitlement AS e ON e.program_id = p.id
GROUP BY 1, 2, 3;

CREATE OR REPLACE VIEW rpcms_reporting.amp_funding AS
SELECT state AS funding_status, count(*) AS funding_records,
       coalesce(sum(commitment_amount), 0) AS commitment_amount,
       coalesce(sum(amount_allocated), 0) AS amount_allocated,
       coalesce(sum(amount_available), 0) AS amount_available
FROM public.g2p_amp_record
WHERE active
GROUP BY 1;
