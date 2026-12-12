-- CardioEMR migration 0012: acceptance tests.  Runs after test_0011 (same database).
\set ON_ERROR_STOP 1
\echo '--- 24. Migration 0012: adverse drug reactions and adherence'
RESET ROLE; RESET SESSION AUTHORIZATION;
SELECT t_as('nurse','00000000-0000-0000-0000-0000000000d7','00000000-0000-0000-0000-00000000c0a1');
SET SESSION AUTHORIZATION cardioemr_api; SET ROLE r_nurse;

-- Carvedilol course 14..02 from test_0001 (patient 1, Pune).
INSERT INTO clinical.adverse_drug_reactions (adr_id, patient_id, centre_id, course_id, drug_id, reaction_text,
  onset_date, severity, action_taken, causality)
SELECT '1d000000-0000-0000-0000-000000001201', patient_id, centre_id, course_id, drug_id, 'symptomatic bradycardia',
       current_date - 3, 'moderate', 'dose_reduced', 'probable'
  FROM clinical.medication_courses WHERE course_id = '14000000-0000-0000-0000-000000000002';
SELECT t_ok(EXISTS (SELECT 1 FROM clinical.adverse_drug_reactions WHERE adr_id = '1d000000-0000-0000-0000-000000001201'),
  'a nurse records a reaction linked to the medicine');
SELECT t_fails($$INSERT INTO clinical.adverse_drug_reactions (patient_id, centre_id, course_id, drug_id, reaction_text,
  onset_date, severity, action_taken)
  SELECT patient_id, centre_id, course_id, (SELECT drug_id FROM ref.drugs WHERE drug_code = 'DAPAGLIFLOZIN'), 'rash',
         current_date, 'mild', 'none'
    FROM clinical.medication_courses WHERE course_id = '14000000-0000-0000-0000-000000000002'$$,
  'a reaction cannot name another drug than its linked medicine', '23514');
SELECT t_fails($$INSERT INTO clinical.adverse_drug_reactions (patient_id, centre_id, drug_id, reaction_text,
  onset_date, severity, action_taken)
  SELECT '10000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-00000000c0a1', drug_id, 'cough',
         current_date + 1, 'mild', 'none' FROM ref.drugs WHERE drug_code = 'RAMIPRIL'$$,
  'a reaction cannot start in the future', '23514');
SELECT t_fails($$UPDATE clinical.adverse_drug_reactions SET reaction_text = 'syncope'
  WHERE adr_id = '1d000000-0000-0000-0000-000000001201'$$, 'the reaction itself cannot be rewritten', '23514');
UPDATE clinical.adverse_drug_reactions SET status = 'resolved', causality = 'certain'
 WHERE adr_id = '1d000000-0000-0000-0000-000000001201';
SELECT t_ok((SELECT resolved_on = current_date FROM clinical.adverse_drug_reactions
             WHERE adr_id = '1d000000-0000-0000-0000-000000001201'), 'resolving a reaction dates it today by default');
SELECT t_fails($$UPDATE clinical.adverse_drug_reactions SET resolved_on = onset_date - 1
  WHERE adr_id = '1d000000-0000-0000-0000-000000001201'$$, 'resolution cannot precede onset', '23514');
UPDATE clinical.adverse_drug_reactions SET status = 'entered_in_error', resolved_on = NULL
 WHERE adr_id = '1d000000-0000-0000-0000-000000001201';
SELECT t_fails($$UPDATE clinical.adverse_drug_reactions SET status = 'active'
  WHERE adr_id = '1d000000-0000-0000-0000-000000001201'$$, 'a reaction entered in error stays so', '23514');
SELECT t_fails($$DELETE FROM clinical.adverse_drug_reactions WHERE adr_id = '1d000000-0000-0000-0000-000000001201'$$,
  'reactions are never deleted', '42501');

-- Adherence: overall and per medicine; never edited.
INSERT INTO clinical.medication_adherence (adherence_id, patient_id, centre_id, course_id, assessed_on, adherence,
  method, barrier)
VALUES ('1d000000-0000-0000-0000-000000001301','10000000-0000-0000-0000-000000000001',
        '00000000-0000-0000-0000-00000000c0a1', NULL, current_date, 'partial', 'self_report', ARRAY['cost']),
       ('1d000000-0000-0000-0000-000000001302','10000000-0000-0000-0000-000000000001',
        '00000000-0000-0000-0000-00000000c0a1', '14000000-0000-0000-0000-000000000002', current_date, 'poor',
        'pill_count', ARRAY['side_effects']);
SELECT t_ok((SELECT count(*) FROM clinical.medication_adherence WHERE patient_id = '10000000-0000-0000-0000-000000000001'
             AND status = 'recorded') >= 2, 'overall and per-medicine adherence recorded');
SELECT t_fails($$UPDATE clinical.medication_adherence SET adherence = 'good'
  WHERE adherence_id = '1d000000-0000-0000-0000-000000001301'$$, 'an adherence assessment is not edited', '23514');
UPDATE clinical.medication_adherence SET status = 'entered_in_error'
 WHERE adherence_id = '1d000000-0000-0000-0000-000000001301';
SELECT t_ok((SELECT status FROM clinical.medication_adherence WHERE adherence_id = '1d000000-0000-0000-0000-000000001301')
            = 'entered_in_error', 'a wrong assessment is marked entered in error');
SELECT t_fails($$INSERT INTO clinical.medication_adherence (patient_id, centre_id, assessed_on, adherence)
  VALUES ('10000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-00000000c0a1', current_date + 2, 'good')$$,
  'adherence cannot be assessed in the future', '23514');
RESET ROLE; SET ROLE r_assistant;
SELECT t_fails($$INSERT INTO clinical.medication_adherence (patient_id, centre_id, adherence)
  VALUES ('10000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-00000000c0a1', 'good')$$,
  'assistants do not record adherence', '42501');
RESET ROLE; RESET SESSION AUTHORIZATION;
SELECT t_ok((SELECT count(*) FROM ref.api_error_map WHERE error_code IN ('ADR_FUTURE_ONSET','ADR_ENTERED_IN_ERROR',
             'ADR_FACTS_FIXED','ADR_COURSE_DRUG','ADR_RESOLVED_BEFORE_ONSET','ADHERENCE_FUTURE','ADHERENCE_FIXED')) = 7,
  'reaction and adherence errors are mapped');
