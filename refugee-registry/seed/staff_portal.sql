-- Register local RPCMS links in the official Staff Portal's IAM catalog.
BEGIN;

LOCK TABLE staff_portal_applications IN SHARE ROW EXCLUSIVE MODE;
SELECT setval(
    'staff_portal_applications_id_seq',
    greatest(coalesce(max(id), 1), (SELECT last_value FROM staff_portal_applications_id_seq))
)
FROM staff_portal_applications;

INSERT INTO staff_portal_applications (
    application_mnemonic, application_description, application_url,
    icon_base64, width, "order", active, is_self_registered, created_at, updated_at
)
SELECT tile.mnemonic, tile.description, tile.url,
       icon.icon_base64, coalesce(icon.width, 80), tile.position, true, false, now(), now()
FROM (VALUES
    ('iam-staff-ui', 'Identity & Access Management', 'http://localhost:8035/en', 0, 'iam-staff-ui'),
    ('registry-staff-portal', 'Refugee Registry', 'http://localhost:3000/en',  1, 'iam-staff-ui'),
    ('rpcms-pbms', 'PBMS', 'http://localhost:8069/web',                      2, 'iam-staff-ui'),
    ('rpcms-odk-central', 'ODK Central', 'https://localhost:18443/',          3, 'iam-staff-ui'),
    ('awe-admin-portal', 'Approval Workflow Engine', 'http://localhost:18115/policies', 4, 'awe-admin-portal'),
    ('openg2p-superset', 'Superset Dashboard', 'http://localhost:8088/superset/dashboard/rpcms-national-dashboard/', 5, 'openg2p-superset'),
    ('rpcms-registry-connector', 'Registry Connector API', 'http://localhost:8050/docs', 6, 'iam-staff-ui'),
    ('keycloak', 'Keycloak Admin', 'http://localhost:18080/admin/',           7, 'keycloak'),
    ('rpcms-registry-api', 'Registry Staff API', 'http://localhost:18082/docs', 8, 'iam-staff-ui'),
    ('rpcms-iam-api', 'IAM Staff API', 'http://localhost:18081/docs',          9, 'iam-staff-ui'),
    ('rpcms-partner-management-api', 'Partner Management API', 'http://localhost:18091/docs', 10, 'iam-staff-ui')
) AS tile(mnemonic, description, url, position, icon_mnemonic)
LEFT JOIN staff_portal_applications AS icon ON icon.application_mnemonic = tile.icon_mnemonic
ON CONFLICT (application_mnemonic) DO UPDATE
SET application_description = excluded.application_description,
    application_url = excluded.application_url,
    icon_base64 = coalesce(staff_portal_applications.icon_base64, excluded.icon_base64),
    width = coalesce(staff_portal_applications.width, excluded.width),
    "order" = excluded."order",
    active = true,
    updated_at = now();

-- Hide the default tiles whose UIs are absent from this local Compose stack.
UPDATE staff_portal_applications SET active = false, updated_at = now()
WHERE active AND (application_mnemonic, application_url) IN (
    ('master-data', 'http://localhost:8002'),
    ('openg2p-minio', 'https://minio.openg2p.org')
);

COMMIT;
