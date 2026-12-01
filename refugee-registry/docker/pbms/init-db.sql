-- Odoo refuses to run as the postgres superuser:
--   "Using the database user 'postgres' is a security risk, aborting."
-- So PBMS gets its own non-superuser role that owns both databases.
CREATE ROLE pbms_user WITH LOGIN PASSWORD 'pbmspass' CREATEDB;

-- Odoo's database.
CREATE DATABASE pbms OWNER pbms_user;
-- The background-task / staff-API database.
CREATE DATABASE pbms_bgtask OWNER pbms_user;
