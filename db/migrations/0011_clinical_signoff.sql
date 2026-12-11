-- =====================================================================
-- CardioEMR  migration 0011_clinical_signoff   (2026-12-11)
-- The clinical lead (product owner) reviewed every draft clinical item on
-- the review sheet of 2026-12-11 and accepted all of them as written
-- ("accept all", 2026-12-11 22:35 IST).  Values are unchanged; this
-- migration records the sign-off, as 0004 did for LAI 2020:
--   1. Rule sets ESC_HF_2021_2023, ACC_AHA_2018, ESC_EAS_2019 v1 -> active.
--   2. Every endpoint definition (HF, CAD, lipid; seeded in 0001 and 0006)
--      -> active.
--   3. The nine catalogue stents (0010) -> review_status 'verified'.  The
--      review notes that asked for a check are rewritten as plain facts.
--   4. Protocols CEMR-HF, CEMR-LIPID, CEMR-CAD v1 -> active.
-- Accepted as written, so the gaps the sheet listed stay as they are:
-- perindopril, telmisartan and finerenone have no HF target dose; the
-- 0008 drugs and the adjudication codes have no status and need nothing.
-- =====================================================================

-- 1. Rule sets ---------------------------------------------------------
UPDATE ref.rule_sets
   SET status = 'active', approved_at = '2026-12-11 22:35:15+05:30',
       source_citation = source_citation || '; values verified by the clinical lead 2026-12-11'
 WHERE rule_set_code IN ('ESC_HF_2021_2023', 'ACC_AHA_2018', 'ESC_EAS_2019')
   AND version = 1 AND status = 'draft';

-- 2. Endpoint definitions ----------------------------------------------
UPDATE registry.endpoint_definitions ed
   SET status = 'active'
  FROM registry.registry_protocols p
 WHERE p.protocol_id = ed.protocol_id
   AND p.protocol_code IN ('CEMR-HF', 'CEMR-LIPID', 'CEMR-CAD') AND p.protocol_version = 1
   AND ed.status = 'draft';

-- 3. Stent catalogue ---------------------------------------------------
UPDATE ref.stent_devices SET review_status = 'verified'
 WHERE review_status = 'pending_clinical_review'
   AND platform_name IN ('XIENCE Skypoint', 'Onyx Frontier', 'Ultimaster Nagomi', 'SYNERGY XD', 'SYNERGY MEGATRON',
                         'Angiolite', 'Supraflex Cruz', 'Orsiro', 'BioMatrix Flex');
UPDATE ref.stent_devices SET review_note = NULL
 WHERE manufacturer = 'Abbott Vascular' AND platform_name = 'XIENCE Skypoint';
UPDATE ref.stent_devices SET review_note = 'Large-vessel / left main platform (3.5-5.0 mm)'
 WHERE manufacturer = 'Boston Scientific' AND platform_name = 'SYNERGY MEGATRON';
UPDATE ref.stent_devices SET review_note = NULL
 WHERE manufacturer = 'iVascular' AND platform_name = 'Angiolite';
UPDATE ref.stent_devices SET review_note = 'BioMatrix Flex (stainless steel) confirmed as the model used; BioMatrix Alpha is not in the catalogue'
 WHERE manufacturer = 'Biosensors International' AND platform_name = 'BioMatrix Flex';

-- 4. Registry protocols ------------------------------------------------
UPDATE registry.registry_protocols
   SET status = 'active', approved_at = '2026-12-11 22:35:15+05:30'
 WHERE protocol_code IN ('CEMR-HF', 'CEMR-LIPID', 'CEMR-CAD') AND protocol_version = 1 AND status = 'draft';
