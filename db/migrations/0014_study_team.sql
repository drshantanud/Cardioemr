-- =====================================================================
-- CardioEMR  migration 0014_study_team   (2026-12-12)
-- Study team management by the chief investigator.
--
-- Until now registry.study_memberships (study access and export rights,
-- PRD 9 level 2) could be written only by a platform administrator, so a
-- registry such as CEMR-LIPID had nobody with export rights.  A user with
-- an active chief_investigator membership of a protocol, acting as
-- principal investigator, may now:
--   * see the protocol's study team;
--   * add a member in any study role except chief investigator, with or
--     without export rights, for all participating centres or some;
--   * change a member's export rights, centres or end date, or revoke them.
-- They cannot add or change their own membership (another person's
-- decision), and they are recorded as approved_by.  Chief investigators are
-- still appointed by a platform administrator.  A revoked membership stays
-- revoked; access is granted again as a new membership.
-- =====================================================================
SET check_function_bodies = off;

-- SECURITY DEFINER runs as the owner, so current_user inside is the owner: test the caller's role outside.
CREATE OR REPLACE FUNCTION app._chief_investigator_of(p_user uuid, p_protocol uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, registry AS $$
  SELECT EXISTS (
    SELECT 1 FROM registry.study_memberships
     WHERE user_id = p_user AND protocol_id = p_protocol AND study_role = 'chief_investigator'
       AND status = 'active' AND current_date >= valid_from AND (valid_to IS NULL OR current_date <= valid_to))
$$;
CREATE OR REPLACE FUNCTION app.is_chief_investigator(p_protocol uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT current_user::text = 'r_principal_investigator' AND app._chief_investigator_of(app.current_user_id(), p_protocol)
$$;
REVOKE EXECUTE ON FUNCTION app._chief_investigator_of(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app._chief_investigator_of(uuid, uuid) TO r_principal_investigator, r_research_coordinator,
  r_clinician, r_platform_admin;

CREATE POLICY memberships_team_read ON registry.study_memberships FOR SELECT
  USING (app.is_chief_investigator(protocol_id));
CREATE POLICY memberships_team_add ON registry.study_memberships FOR INSERT
  WITH CHECK (app.is_chief_investigator(protocol_id) AND user_id <> app.current_user_id()
              AND approved_by = app.current_user_id() AND study_role <> 'chief_investigator');
CREATE POLICY memberships_team_change ON registry.study_memberships FOR UPDATE
  USING (app.is_chief_investigator(protocol_id) AND user_id <> app.current_user_id()
         AND study_role <> 'chief_investigator')
  WITH CHECK (app.is_chief_investigator(protocol_id) AND user_id <> app.current_user_id()
              AND approved_by = app.current_user_id() AND study_role <> 'chief_investigator');

GRANT INSERT (user_id, protocol_id, study_role, centre_scope, can_export, valid_from, valid_to, approved_by)
  ON registry.study_memberships TO r_principal_investigator;
GRANT UPDATE (centre_scope, can_export, valid_to, status, approved_by) ON registry.study_memberships
  TO r_principal_investigator;

-- Centres must take part in the protocol; dates must make sense; a revoked membership is final.
CREATE OR REPLACE FUNCTION registry.study_membership_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.status = 'revoked' THEN
    RAISE EXCEPTION 'this membership was revoked; add the person again instead'
      USING ERRCODE = 'check_violation', HINT = 'cemr:MEMBERSHIP_REVOKED';
  END IF;
  IF NEW.centre_scope IS NOT NULL AND (cardinality(NEW.centre_scope) = 0 OR EXISTS (
       SELECT 1 FROM unnest(NEW.centre_scope) c
        WHERE NOT app._is_protocol_site(NEW.protocol_id, c))) THEN
    RAISE EXCEPTION 'every centre must be a participating site of the protocol'
      USING ERRCODE = 'check_violation', HINT = 'cemr:MEMBERSHIP_CENTRE';
  END IF;
  IF NEW.valid_to IS NOT NULL AND NEW.valid_to < NEW.valid_from THEN
    RAISE EXCEPTION 'the membership ends before it starts'
      USING ERRCODE = 'check_violation', HINT = 'cemr:MEMBERSHIP_DATES';
  END IF;
  RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION app._is_protocol_site(p_protocol uuid, p_centre uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, registry AS $$
  SELECT EXISTS (SELECT 1 FROM registry.protocol_sites WHERE protocol_id = p_protocol AND centre_id = p_centre)
$$;
CREATE TRIGGER study_membership_guard BEFORE INSERT OR UPDATE ON registry.study_memberships
  FOR EACH ROW EXECUTE FUNCTION registry.study_membership_guard();

-- Users the chief investigator can pick: active users holding an active role at a participating site of the
-- protocol, with their name and email only.
CREATE OR REPLACE FUNCTION app.study_team_candidates(p_protocol uuid)
RETURNS TABLE (user_id uuid, full_name text, email text, centre_names text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, iam, registry AS $$
  SELECT u.user_id, u.full_name, u.email::text, array_agg(DISTINCT c.centre_name ORDER BY c.centre_name)
    FROM iam.users u JOIN iam.user_centre_roles r ON r.user_id = u.user_id AND r.status = 'active'
     AND current_date >= r.valid_from AND (r.valid_to IS NULL OR current_date <= r.valid_to)
    JOIN registry.protocol_sites s ON s.centre_id = r.centre_id AND s.protocol_id = p_protocol
    JOIN iam.centres c ON c.centre_id = r.centre_id
   WHERE u.status = 'active' AND app._chief_investigator_of(app.current_user_id(), p_protocol)
   GROUP BY u.user_id, u.full_name, u.email
   ORDER BY u.full_name
$$;
REVOKE EXECUTE ON FUNCTION app.study_team_candidates(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.study_team_candidates(uuid) TO r_principal_investigator;

-- Participating centres of a protocol, by name, for the centre picker.
CREATE OR REPLACE FUNCTION app.protocol_site_names(p_protocol uuid)
RETURNS TABLE (centre_id uuid, centre_name text, centre_code text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, iam, registry AS $$
  SELECT c.centre_id, c.centre_name, c.centre_code FROM registry.protocol_sites s JOIN iam.centres c USING (centre_id)
   WHERE s.protocol_id = p_protocol ORDER BY c.centre_name
$$;
REVOKE EXECUTE ON FUNCTION app.protocol_site_names(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.protocol_site_names(uuid) TO r_clinician, r_research_coordinator, r_principal_investigator;

INSERT INTO ref.api_error_map (source_kind, source_name, error_code, http_status, title) VALUES
 ('hint','cemr:MEMBERSHIP_REVOKED','MEMBERSHIP_REVOKED',409,'This membership was revoked'),
 ('hint','cemr:MEMBERSHIP_CENTRE','MEMBERSHIP_CENTRE',422,'A centre is not a participating site of the protocol'),
 ('hint','cemr:MEMBERSHIP_DATES','MEMBERSHIP_DATES',422,'The membership ends before it starts'),
 ('constraint','study_memberships_one_active','MEMBERSHIP_EXISTS',409,'This person already holds this study role')
ON CONFLICT DO NOTHING;
