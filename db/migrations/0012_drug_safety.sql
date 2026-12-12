-- =====================================================================
-- CardioEMR  migration 0012_drug_safety   (2026-12-12)
-- Adverse drug reactions and medication adherence, recorded from the
-- consultation and the patient record.  Both tables exist since 0001;
-- this adds what the web app needs to use them safely:
--   * an ADR names the drug of the course it is linked to, cannot start
--     in the future, and keeps its facts (drug, course, reaction, onset):
--     a wrong one is marked entered in error and recorded again.  Severity,
--     causality, the action taken and resolution can be updated.
--   * resolved_on for a resolved reaction.
--   * an adherence assessment cannot be dated in the future and is never
--     edited: a wrong one is marked entered in error.
-- =====================================================================
SET check_function_bodies = off;

ALTER TABLE clinical.adverse_drug_reactions
  ADD COLUMN resolved_on date,
  ADD CONSTRAINT adr_resolved_after_onset CHECK (resolved_on IS NULL OR resolved_on >= onset_date),
  ADD CONSTRAINT adr_resolved_on_only_when_resolved CHECK (resolved_on IS NULL OR status = 'resolved');

ALTER TABLE clinical.medication_adherence
  ADD COLUMN status text NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded','entered_in_error'));

CREATE OR REPLACE FUNCTION clinical.adr_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.onset_date > current_date THEN
      RAISE EXCEPTION 'the reaction cannot start in the future'
        USING ERRCODE = 'check_violation', HINT = 'cemr:ADR_FUTURE_ONSET';
    END IF;
  ELSE
    IF OLD.status = 'entered_in_error' THEN
      RAISE EXCEPTION 'this reaction was marked entered in error'
        USING ERRCODE = 'check_violation', HINT = 'cemr:ADR_ENTERED_IN_ERROR';
    END IF;
    IF (NEW.patient_id, NEW.centre_id, NEW.drug_id, NEW.reaction_text, NEW.onset_date)
       IS DISTINCT FROM (OLD.patient_id, OLD.centre_id, OLD.drug_id, OLD.reaction_text, OLD.onset_date)
       OR NEW.course_id IS DISTINCT FROM OLD.course_id THEN
      RAISE EXCEPTION 'the drug, reaction and onset of a recorded reaction cannot change; mark it entered in error and record it again'
        USING ERRCODE = 'check_violation', HINT = 'cemr:ADR_FACTS_FIXED';
    END IF;
  END IF;
  IF NEW.course_id IS NOT NULL AND NOT EXISTS (
       SELECT 1 FROM clinical.medication_courses c WHERE c.course_id = NEW.course_id AND c.drug_id = NEW.drug_id) THEN
    RAISE EXCEPTION 'the reaction names a different drug from the medicine it is linked to'
      USING ERRCODE = 'check_violation', HINT = 'cemr:ADR_COURSE_DRUG';
  END IF;
  IF NEW.status = 'resolved' AND NEW.resolved_on IS NULL THEN
    NEW.resolved_on := current_date;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER adr_guard BEFORE INSERT OR UPDATE ON clinical.adverse_drug_reactions
  FOR EACH ROW EXECUTE FUNCTION clinical.adr_guard();

CREATE OR REPLACE FUNCTION clinical.adherence_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.assessed_on > current_date THEN
      RAISE EXCEPTION 'adherence cannot be assessed in the future'
        USING ERRCODE = 'check_violation', HINT = 'cemr:ADHERENCE_FUTURE';
    END IF;
    IF NEW.status <> 'recorded' THEN
      RAISE EXCEPTION 'a new adherence assessment is recorded' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.status = 'entered_in_error'
     OR NEW.status <> 'entered_in_error'
     OR (to_jsonb(NEW) - ARRAY['status','updated_at','updated_by','row_version'])
        IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status','updated_at','updated_by','row_version']) THEN
    RAISE EXCEPTION 'an adherence assessment is not edited; mark it entered in error and record it again'
      USING ERRCODE = 'check_violation', HINT = 'cemr:ADHERENCE_FIXED';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER adherence_guard BEFORE INSERT OR UPDATE ON clinical.medication_adherence
  FOR EACH ROW EXECUTE FUNCTION clinical.adherence_guard();

CREATE INDEX medication_adherence_course ON clinical.medication_adherence (course_id, assessed_on DESC)
  WHERE course_id IS NOT NULL;
CREATE INDEX adr_course ON clinical.adverse_drug_reactions (course_id) WHERE course_id IS NOT NULL;

INSERT INTO ref.api_error_map (source_kind, source_name, error_code, http_status, title) VALUES
 ('hint','cemr:ADR_FUTURE_ONSET','ADR_FUTURE_ONSET',422,'The reaction cannot start in the future'),
 ('hint','cemr:ADR_ENTERED_IN_ERROR','ADR_ENTERED_IN_ERROR',409,'This reaction was marked entered in error'),
 ('hint','cemr:ADR_FACTS_FIXED','ADR_FACTS_FIXED',409,'The drug, reaction and onset of a recorded reaction cannot change'),
 ('hint','cemr:ADR_COURSE_DRUG','ADR_COURSE_DRUG',422,'The reaction names a different drug from the linked medicine'),
 ('constraint','adr_resolved_after_onset','ADR_RESOLVED_BEFORE_ONSET',422,'Resolution date is before the onset'),
 ('hint','cemr:ADHERENCE_FUTURE','ADHERENCE_FUTURE',422,'Adherence cannot be assessed in the future'),
 ('hint','cemr:ADHERENCE_FIXED','ADHERENCE_FIXED',409,'An adherence assessment is not edited')
ON CONFLICT DO NOTHING;
