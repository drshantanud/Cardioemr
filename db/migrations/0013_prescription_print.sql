-- =====================================================================
-- CardioEMR  migration 0013_prescription_print   (2026-12-12)
-- Printable prescription from a consultation.
--   * iam.users.qualifications: printed under the prescriber's name next to
--     the registration number already held in professional_reg_no.
--   * audit.access_log gets access type 'prescription_print', written each
--     time a prescription is opened for printing.
-- =====================================================================
ALTER TABLE iam.users ADD COLUMN qualifications text CHECK (length(qualifications) <= 200);

ALTER TABLE audit.access_log DROP CONSTRAINT access_log_access_type_check;
ALTER TABLE audit.access_log ADD CONSTRAINT access_log_access_type_check
  CHECK (access_type IN ('patient_record_view','document_view','document_download','export_download','search',
                         'login','logout','failed_login','permission_denied','prescription_print'));

-- Letterhead of a centre.  iam.centres is readable through a policy that
-- also looks at study sites, which front-desk roles cannot read; this narrow
-- definer returns only a centre's printable details (name, address, phone,
-- email: what is on its signboard).  The API passes app.visible_centre(),
-- evaluated as the caller, so it is the centre the request acts at.
CREATE OR REPLACE FUNCTION app.centre_letterhead(p_centre uuid)
RETURNS TABLE (centre_name text, address text, contact_phone text, contact_email text, organisation_name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, iam AS $$
  SELECT c.centre_name, c.address, c.contact_phone, c.contact_email::text, o.organisation_name
    FROM iam.centres c JOIN iam.organisations o USING (organisation_id)
   WHERE c.centre_id = p_centre
$$;
REVOKE EXECUTE ON FUNCTION app.centre_letterhead(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.centre_letterhead(uuid) TO r_assistant, r_nurse, r_clinician, r_research_coordinator,
  r_principal_investigator;
