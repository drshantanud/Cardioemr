-- CardioEMR migration 0014: acceptance tests.  Runs after test_0013 (same database).
-- From earlier tests: PI A (d4) is chief investigator of CEMR-HF and CEMR-CAD, not CEMR-LIPID.
\set ON_ERROR_STOP 1
\echo '--- 26. Migration 0014: study team managed by the chief investigator'
RESET ROLE; RESET SESSION AUTHORIZATION;
SELECT t_as('principal_investigator','00000000-0000-0000-0000-0000000000d4','00000000-0000-0000-0000-00000000c0a1');
INSERT INTO iam.user_centre_roles (user_id, organisation_id, centre_id, role)
SELECT '00000000-0000-0000-0000-0000000000d4','00000000-0000-0000-0000-0000000000a1','00000000-0000-0000-0000-00000000c0a1',
       'principal_investigator'
 WHERE NOT EXISTS (SELECT 1 FROM iam.user_centre_roles WHERE user_id = '00000000-0000-0000-0000-0000000000d4'
                     AND role = 'principal_investigator' AND centre_id = '00000000-0000-0000-0000-00000000c0a1');
SET SESSION AUTHORIZATION cardioemr_api; SET ROLE r_principal_investigator;
SELECT t_ok(app.is_chief_investigator((SELECT protocol_id FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF')),
  'PI A is chief investigator of CEMR-HF');
INSERT INTO registry.study_memberships (user_id, protocol_id, study_role, approved_by, can_export)
SELECT '00000000-0000-0000-0000-0000000000d7', protocol_id, 'statistician', '00000000-0000-0000-0000-0000000000d4', true
  FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF'
RETURNING membership_id;
SELECT t_ok((SELECT count(*) FROM registry.study_memberships
             WHERE protocol_id = (SELECT protocol_id FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF')) >= 2,
  'the chief investigator adds a member with export rights and sees the team');
SELECT t_fails($$INSERT INTO registry.study_memberships (user_id, protocol_id, study_role, approved_by)
  SELECT '00000000-0000-0000-0000-0000000000d7', protocol_id, 'chief_investigator', '00000000-0000-0000-0000-0000000000d4'
    FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF'$$, 'nobody but an administrator appoints a chief investigator', '42501');
SELECT t_fails($$INSERT INTO registry.study_memberships (user_id, protocol_id, study_role, approved_by)
  SELECT '00000000-0000-0000-0000-0000000000d4', protocol_id, 'monitor', '00000000-0000-0000-0000-0000000000d4'
    FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF'$$, 'nobody adds themselves', '42501');
SELECT t_fails($$INSERT INTO registry.study_memberships (user_id, protocol_id, study_role, approved_by)
  SELECT '00000000-0000-0000-0000-0000000000d7', protocol_id, 'monitor', '00000000-0000-0000-0000-0000000000d4'
    FROM registry.registry_protocols WHERE protocol_code = 'CEMR-LIPID'$$,
  'a chief investigator of one protocol cannot add to another', '42501');
SELECT t_fails($$UPDATE registry.study_memberships SET centre_scope = ARRAY[gen_random_uuid()]
  WHERE membership_id = (SELECT membership_id FROM registry.study_memberships WHERE user_id = '00000000-0000-0000-0000-0000000000d7' AND study_role = 'statistician')$$, 'centres must be participating sites', '23514');
SELECT t_fails($$UPDATE registry.study_memberships SET study_role = 'monitor'
  WHERE membership_id = (SELECT membership_id FROM registry.study_memberships WHERE user_id = '00000000-0000-0000-0000-0000000000d7' AND study_role = 'statistician')$$, 'the study role is not changed in place', '42501');
UPDATE registry.study_memberships SET can_export = false WHERE membership_id = (SELECT membership_id FROM registry.study_memberships WHERE user_id = '00000000-0000-0000-0000-0000000000d7' AND study_role = 'statistician');
SELECT t_ok(NOT (SELECT can_export FROM registry.study_memberships WHERE membership_id = (SELECT membership_id FROM registry.study_memberships WHERE user_id = '00000000-0000-0000-0000-0000000000d7' AND study_role = 'statistician')),
  'export rights are withdrawn');
UPDATE registry.study_memberships SET status = 'revoked' WHERE membership_id = (SELECT membership_id FROM registry.study_memberships WHERE user_id = '00000000-0000-0000-0000-0000000000d7' AND study_role = 'statistician');
SELECT t_fails($$UPDATE registry.study_memberships SET status = 'active'
  WHERE membership_id = (SELECT membership_id FROM registry.study_memberships WHERE user_id = '00000000-0000-0000-0000-0000000000d7' AND study_role = 'statistician')$$, 'a revoked membership stays revoked', '23514');
SELECT t_fails($$UPDATE registry.study_memberships SET can_export = false
  WHERE study_role = 'chief_investigator' AND user_id = '00000000-0000-0000-0000-0000000000d4'$$,
  'the chief investigator cannot change their own membership', '42501');
RESET ROLE; SET ROLE r_research_coordinator;
SELECT t_ok(NOT app.is_chief_investigator((SELECT protocol_id FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF')),
  'acting as another role is not acting as chief investigator');
RESET ROLE; RESET SESSION AUTHORIZATION;
