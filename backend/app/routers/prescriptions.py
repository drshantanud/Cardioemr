"""Printable prescription for one consultation (migration 0013).

Everything the printed page needs in one response: the centre's letterhead,
the prescriber (the clinician who signed, else the one writing the draft)
with qualifications and registration number, the patient, the diagnoses,
vitals and allergies recorded at that consultation, and the medicines in
force at the end of that day with their dose, how often, for how long and
the instructions.  Medicines held or stopped at the consultation are listed
apart so the patient knows to stop them.

A draft can be previewed (the page prints DRAFT across it); only a signed or
amended consultation is a valid prescription.  Each call is logged in
audit.access_log as 'prescription_print'."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends

from ..context import Ctx, roles
from ..errors import Problem
from .enrolment import _jsonable
from .patients import age_on

router = APIRouter(tags=["Consultations"])
READERS = roles("assistant", "nurse", "clinician", "research_coordinator", "principal_investigator")

DOSING = ("initiate", "increase", "decrease", "change_frequency", "switch_product", "resume", "record_external",
          "reconcile_continue")

# The medicines a patient is to take after the consultation day, from the dose in force on that day.
MEDICINES_SQL = """
    SELECT c.course_id, d.drug_code, d.generic_name, c.indication, c.started_on,
           e.event_type, e.effective_date, e.encounter_id = %(enc)s AS changed_here, e.brand_name_text,
           e.strength_label, e.dose_quantity, e.dose_unit, e.frequency_code, e.doses_per_day, e.route,
           e.duration_days, e.instructions, e.prescriber_source, e.reason_text, rc.display_name AS reason
      FROM clinical.medication_courses c JOIN ref.drugs d USING (drug_id)
      CROSS JOIN LATERAL clinical.course_dose_on(c.course_id, %(on)s) cur
      JOIN clinical.medication_events e ON e.medication_event_id = cur.medication_event_id
      LEFT JOIN ref.concepts rc ON rc.concept_id = e.reason_concept_id
     WHERE c.patient_id = %(p)s AND c.status <> 'entered_in_error' AND c.started_on <= %(on)s
     ORDER BY d.generic_name"""


@router.get("/encounters/{encounter_id}/prescription")
def prescription(encounter_id: uuid.UUID, ctx: Ctx = Depends(READERS)):
    enc = ctx.one(
        "SELECT e.encounter_id, e.patient_id, e.encounter_type, e.encounter_start, e.status, e.signed_at, "
        "e.lifestyle_advice, e.patient_education, e.referral_to, e.follow_up_date, "
        "coalesce(e.signed_by, e.clinician_id) AS prescriber_id FROM clinical.encounters e WHERE e.encounter_id = %s",
        (encounter_id,))
    if enc is None or enc["status"] == "entered_in_error":
        raise Problem(404, "NOT_FOUND", "Consultation not found at this centre")
    on: date = enc["encounter_start"].date()
    centre = ctx.one("SELECT * FROM app.centre_letterhead(app.visible_centre())")
    prescriber = ctx.one("SELECT full_name, qualifications, professional_reg_no FROM iam.users WHERE user_id = %s",
                         (enc["prescriber_id"],))
    reg = ctx.one(
        "SELECT local_patient_code, first_name, middle_name, last_name, sex, date_of_birth, mobile "
        "FROM clinical.patient_registrations WHERE patient_id = %s", (enc["patient_id"],))
    rows = ctx.all(MEDICINES_SQL, {"enc": encounter_id, "on": on, "p": enc["patient_id"]})
    take = [r for r in rows if r["event_type"] in DOSING]
    stopped_here = [r for r in rows if r["event_type"] in ("hold", "discontinue") and r["changed_here"]]
    ctx.log_access("prescription_print", enc["patient_id"], "clinical.encounters", encounter_id)
    return _jsonable({
        "encounter_id": encounter_id,
        "status": enc["status"],
        "is_valid": enc["status"] in ("signed", "amended"),
        "date": on,
        "signed_at": enc["signed_at"],
        "centre": centre,
        "prescriber": prescriber,
        "patient": {
            "local_patient_code": reg["local_patient_code"],
            "display_name": " ".join(p for p in (reg["first_name"], reg["middle_name"], reg["last_name"]) if p),
            "sex": reg["sex"], "age_years": age_on(reg["date_of_birth"], on), "mobile": reg["mobile"],
        },
        "diagnoses": ctx.all(
            "SELECT coalesce(d.diagnosis_text, c.display_name) AS text, d.icd10_code, d.is_principal "
            "FROM clinical.diagnoses d LEFT JOIN ref.concepts c USING (concept_id) "
            "WHERE d.encounter_id = %s AND d.status <> 'entered_in_error' "
            "ORDER BY d.is_principal DESC, d.created_at", (encounter_id,)),
        "vitals": ctx.one(
            "SELECT systolic_bp, diastolic_bp, heart_rate, weight_kg, spo2 FROM clinical.vital_signs "
            "WHERE encounter_id = %s AND status = 'final' ORDER BY measured_at DESC LIMIT 1", (encounter_id,)),
        "allergies": ctx.all(
            "SELECT allergen_text, reaction, severity FROM clinical.allergies WHERE patient_id = %s AND status = 'active' "
            "ORDER BY created_at", (enc["patient_id"],)),
        "medicines": [{k: r[k] for k in r if k not in ("reason_text", "reason")} for r in take],
        "stopped": [{"generic_name": r["generic_name"], "action": "held" if r["event_type"] == "hold" else "stopped",
                     "reason": r["reason"] or r["reason_text"]} for r in stopped_here],
        # the clinical plan is for the record; the patient's copy carries the advice written for them
        "advice": {k: enc[k] for k in ("lifestyle_advice", "patient_education", "referral_to")},
        "follow_up_date": enc["follow_up_date"],
    })
