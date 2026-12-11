-- CardioEMR migration 0011: acceptance tests.  Runs after test_0010 (same database).
\set ON_ERROR_STOP 1
\echo '--- 23. Migration 0011: clinical sign-off of the draft items'
RESET ROLE; RESET SESSION AUTHORIZATION;
SELECT t_ok((SELECT count(*) FROM ref.rule_sets
             WHERE rule_set_code IN ('ESC_HF_2021_2023','ACC_AHA_2018','ESC_EAS_2019') AND version = 1
               AND status = 'active' AND approved_at IS NOT NULL) = 3,
  'ESC HF, ACC/AHA and ESC/EAS rule sets active with an approval date');
SELECT t_ok(NOT EXISTS (SELECT 1 FROM ref.rule_sets WHERE status = 'draft'), 'no rule set left in draft');
SELECT t_ok((SELECT count(*) FROM ref.hf_target_doses t JOIN ref.rule_sets rs USING (rule_set_id)
             WHERE rs.rule_set_code = 'ESC_HF_2021_2023') = 18
        AND (SELECT count(*) FROM ref.statin_intensity_rules t JOIN ref.rule_sets rs USING (rule_set_id)
             WHERE rs.rule_set_code = 'ACC_AHA_2018') = 17
        AND (SELECT count(*) FROM ref.ldl_target_rules t JOIN ref.rule_sets rs USING (rule_set_id)
             WHERE rs.rule_set_code = 'ESC_EAS_2019') = 5,
  'rule set values unchanged: 18 target doses, 17 statin bands, 5 LDL-C goals');
SELECT t_ok((SELECT count(*) FROM registry.endpoint_definitions WHERE status = 'active') = 18
        AND NOT EXISTS (SELECT 1 FROM registry.endpoint_definitions WHERE status <> 'active'),
  'all 18 endpoint definitions active');
SELECT t_ok((SELECT count(*) FROM ref.stent_devices WHERE review_status = 'verified') = 9
        AND NOT EXISTS (SELECT 1 FROM ref.stent_devices WHERE review_status = 'pending_clinical_review'),
  'the nine catalogue stents are verified');
SELECT t_ok(NOT EXISTS (SELECT 1 FROM ref.stent_devices WHERE review_note ILIKE '%confirm%' AND review_note NOT ILIKE '%confirmed%'),
  'no stent review note still asks for a check');
SELECT t_ok((SELECT count(*) FROM registry.registry_protocols
             WHERE protocol_code IN ('CEMR-HF','CEMR-LIPID','CEMR-CAD') AND protocol_version = 1
               AND status = 'active' AND approved_at IS NOT NULL) = 3,
  'the three registry protocols active with an approval date');
