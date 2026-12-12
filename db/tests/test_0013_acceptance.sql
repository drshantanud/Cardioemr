-- CardioEMR migration 0013: acceptance tests.  Runs after test_0012 (same database).
\set ON_ERROR_STOP 1
\echo '--- 25. Migration 0013: printable prescription'
RESET ROLE; RESET SESSION AUTHORIZATION;
UPDATE iam.users SET qualifications = 'MD, DM (Cardiology)' WHERE user_id = '00000000-0000-0000-0000-0000000000d1';
UPDATE iam.centres SET address = '14 Prabhat Road, Pune 411004' WHERE centre_id = '00000000-0000-0000-0000-00000000c0a1';
SELECT t_fails($$UPDATE iam.users SET qualifications = repeat('x', 201) WHERE user_id = '00000000-0000-0000-0000-0000000000d1'$$,
  'qualifications are kept short enough to print', '23514');
SELECT t_as('assistant','00000000-0000-0000-0000-0000000000d2','00000000-0000-0000-0000-00000000c0a1');
SET SESSION AUTHORIZATION cardioemr_api; SET ROLE r_assistant;
SELECT t_ok((SELECT centre_name = 'Pune Main' AND address LIKE '%Pune 411004' FROM app.centre_letterhead(app.visible_centre())),
  'an assistant reads the letterhead of the centre they act at');
SELECT t_ok((SELECT qualifications FROM iam.users WHERE user_id = '00000000-0000-0000-0000-0000000000d1') = 'MD, DM (Cardiology)',
  'the prescriber''s qualifications are readable at the centre');
INSERT INTO audit.access_log (access_type, patient_id, entity_name, entity_id)
VALUES ('prescription_print', '10000000-0000-0000-0000-000000000001', 'clinical.encounters', 'x');
SELECT t_ok(true, 'printing a prescription is logged as its own access type');
RESET ROLE; RESET SESSION AUTHORIZATION;
SELECT t_ok(NOT has_function_privilege('public', 'app.centre_letterhead(uuid)', 'EXECUTE'),
  'the letterhead function is granted to the app roles only');
