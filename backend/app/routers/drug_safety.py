"""Adverse drug reactions and medication adherence (migration 0012).

An adverse drug reaction names the drug, and usually the medicine (course)
the patient was taking.  Its facts (drug, reaction, onset) are fixed once
recorded; severity, causality, the action taken and resolution can be
updated with a reason.  Recording a reaction does not change the medicine:
the clinician holds, reduces or stops it from the medicines list, and
records an allergy separately when the reaction is allergic.

Adherence is assessed for all medicines together, or for one medicine, on a
date, with how it was assessed and the barriers found.  An assessment is
never edited; a wrong one is marked entered in error."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..context import Ctx, etag, require_change_reason, roles
from ..errors import Problem
from .consultations import _encounter_row, _patient_here
from .enrolment import _jsonable, _versioned_update

router = APIRouter(tags=["Drug safety"])
READERS = roles("assistant", "nurse", "clinician", "research_coordinator", "principal_investigator")
ADR_WRITERS = roles("nurse", "clinician")
ADHERENCE_WRITERS = roles("nurse", "clinician", "research_coordinator")

Severity = Literal["mild", "moderate", "severe", "life_threatening"]
Action = Literal["none", "dose_reduced", "held", "discontinued", "switched"]
Causality = Literal["certain", "probable", "possible", "unlikely", "unassessable"]
Barrier = Literal["cost", "side_effects", "forgetfulness", "pill_burden", "availability", "belief", "other"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewReaction(Strict):
    course_id: uuid.UUID | None = None
    drug_code: str | None = Field(None, pattern=r"^[A-Z0-9_]+$")
    reaction_text: str = Field(min_length=2, max_length=300)
    onset_date: date
    severity: Severity
    action_taken: Action
    causality: Causality | None = None
    supporting_result_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one_drug(self):
        if (self.course_id is None) == (self.drug_code is None):
            raise ValueError("give either course_id (a medicine on the list) or drug_code")
        return self


class ReactionUpdate(Strict):
    status: Literal["active", "resolved", "entered_in_error"] | None = None
    resolved_on: date | None = None
    severity: Severity | None = None
    action_taken: Action | None = None
    causality: Causality | None = None


class NewAdherence(Strict):
    course_id: uuid.UUID | None = Field(None, description="Empty for all medicines together")
    encounter_id: uuid.UUID | None = None
    assessed_on: date | None = None
    adherence: Literal["good", "partial", "poor", "unknown"]
    method: Literal["self_report", "pill_count", "refill_record", "questionnaire", "caregiver"] | None = None
    barriers: list[Barrier] = Field(default_factory=list, max_length=7)
    notes: str | None = Field(None, max_length=1000)


class AdherenceUpdate(Strict):
    status: Literal["entered_in_error"]


REACTION_SELECT = """
    SELECT r.adr_id, r.patient_id, r.course_id, d.drug_code, d.generic_name, r.reaction_text, r.onset_date,
           r.severity, r.action_taken, r.causality, r.supporting_result_id, r.status, r.resolved_on,
           r.created_at, u.full_name AS recorded_by_name, r.row_version
      FROM clinical.adverse_drug_reactions r JOIN ref.drugs d USING (drug_id)
      LEFT JOIN iam.users u ON u.user_id = r.created_by """

ADHERENCE_SELECT = """
    SELECT a.adherence_id, a.patient_id, a.course_id, d.drug_code, d.generic_name, a.encounter_id, a.assessed_on,
           a.adherence, a.method, coalesce(a.barrier, '{}') AS barriers, a.notes, a.status, a.created_at,
           u.full_name AS recorded_by_name, a.row_version
      FROM clinical.medication_adherence a
      LEFT JOIN clinical.medication_courses c USING (course_id) LEFT JOIN ref.drugs d ON d.drug_id = c.drug_id
      LEFT JOIN iam.users u ON u.user_id = a.created_by """


def _reaction(ctx: Ctx, adr_id) -> dict:
    row = ctx.one(REACTION_SELECT + "WHERE r.adr_id = %s", (adr_id,))
    if row is None:
        raise Problem(404, "NOT_FOUND", "Reaction not found at this centre")
    return _jsonable(row)


def _adherence(ctx: Ctx, adherence_id) -> dict:
    row = ctx.one(ADHERENCE_SELECT + "WHERE a.adherence_id = %s", (adherence_id,))
    if row is None:
        raise Problem(404, "NOT_FOUND", "Adherence assessment not found at this centre")
    return _jsonable(row)


def _course(ctx: Ctx, patient_id: uuid.UUID, course_id: uuid.UUID) -> dict:
    c = ctx.one("SELECT course_id, drug_id FROM clinical.medication_courses WHERE course_id = %s AND patient_id = %s "
                "AND status <> 'entered_in_error'", (course_id, patient_id))
    if c is None:
        raise Problem(422, "VALIDATION_FAILED", "Unknown medicine for this patient", detail=str(course_id))
    return c


def active_reactions(ctx: Ctx, patient_id) -> list[dict]:
    return ctx.all(REACTION_SELECT + "WHERE r.patient_id = %s AND r.status = 'active' ORDER BY r.onset_date DESC",
                   (patient_id,))


def latest_adherence(ctx: Ctx, patient_id) -> dict | None:
    """The latest assessment of all medicines together."""
    return ctx.one(ADHERENCE_SELECT + "WHERE a.patient_id = %s AND a.status = 'recorded' AND a.course_id IS NULL "
                   "ORDER BY a.assessed_on DESC, a.created_at DESC LIMIT 1", (patient_id,))


# --- adverse drug reactions ------------------------------------------------------------

@router.get("/patients/{patient_id}/adverse-drug-reactions")
def list_reactions(patient_id: uuid.UUID, include_inactive: bool = True, ctx: Ctx = Depends(READERS)):
    _patient_here(ctx, patient_id)
    where = "r.status <> 'entered_in_error'" if include_inactive else "r.status = 'active'"
    rows = ctx.all(REACTION_SELECT + f"WHERE r.patient_id = %s AND {where} "
                   "ORDER BY (r.status = 'active') DESC, r.onset_date DESC, r.created_at DESC", (patient_id,))
    return {"items": _jsonable(rows)}


@router.post("/patients/{patient_id}/adverse-drug-reactions", status_code=201)
def record_reaction(patient_id: uuid.UUID, body: NewReaction, ctx: Ctx = Depends(ADR_WRITERS)):
    _patient_here(ctx, patient_id)
    if body.course_id:
        drug_id = _course(ctx, patient_id, body.course_id)["drug_id"]
    else:
        d = ctx.one("SELECT drug_id FROM ref.drugs WHERE drug_code = %s", (body.drug_code,))
        if d is None:
            raise Problem(422, "VALIDATION_FAILED", "Unknown drug", detail=body.drug_code)
        drug_id = d["drug_id"]
    if body.supporting_result_id and ctx.one("SELECT 1 FROM clinical.lab_results WHERE result_id = %s AND patient_id = %s",
                                             (body.supporting_result_id, patient_id)) is None:
        raise Problem(422, "VALIDATION_FAILED", "Unknown result for this patient", detail=str(body.supporting_result_id))
    row = ctx.one(
        "INSERT INTO clinical.adverse_drug_reactions (patient_id, centre_id, course_id, drug_id, reaction_text, "
        "onset_date, severity, action_taken, causality, supporting_result_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING adr_id",
        (patient_id, ctx.centre_id, body.course_id, drug_id, body.reaction_text, body.onset_date, body.severity,
         body.action_taken, body.causality, body.supporting_result_id))
    out = _reaction(ctx, row["adr_id"])
    return JSONResponse(out, status_code=201, headers={"ETag": etag(out["row_version"]),
                                                       "Location": f"/api/v1/adverse-drug-reactions/{row['adr_id']}"})


@router.patch("/adverse-drug-reactions/{adr_id}")
def update_reaction(adr_id: uuid.UUID, body: ReactionUpdate, if_match: str = Header(...),
                    ctx: Ctx = Depends(ADR_WRITERS)):
    require_change_reason(ctx)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise Problem(400, "VALIDATION_FAILED", "Nothing to change")
    if changes.get("status") in ("active", "entered_in_error") and "resolved_on" not in changes:
        changes["resolved_on"] = None
    _versioned_update(ctx, "clinical.adverse_drug_reactions", "adr_id", adr_id, if_match, changes)
    out = _reaction(ctx, adr_id)
    return JSONResponse(out, headers={"ETag": etag(out["row_version"])})


# --- adherence ---------------------------------------------------------------------------

@router.get("/patients/{patient_id}/adherence")
def list_adherence(patient_id: uuid.UUID, limit: int = Query(20, ge=1, le=100), ctx: Ctx = Depends(READERS)):
    _patient_here(ctx, patient_id)
    rows = ctx.all(ADHERENCE_SELECT + "WHERE a.patient_id = %s AND a.status = 'recorded' "
                   "ORDER BY a.assessed_on DESC, a.created_at DESC LIMIT %s", (patient_id, limit))
    return {"items": _jsonable(rows)}


@router.post("/patients/{patient_id}/adherence", status_code=201)
def record_adherence(patient_id: uuid.UUID, body: NewAdherence, ctx: Ctx = Depends(ADHERENCE_WRITERS)):
    _patient_here(ctx, patient_id)
    if body.course_id:
        _course(ctx, patient_id, body.course_id)
    if body.encounter_id and _encounter_row(ctx, body.encounter_id)["patient_id"] != patient_id:
        raise Problem(422, "VALIDATION_FAILED", "The consultation is for another patient")
    row = ctx.one(
        "INSERT INTO clinical.medication_adherence (patient_id, centre_id, course_id, encounter_id, assessed_on, "
        "adherence, method, barrier, notes) VALUES (%s, %s, %s, %s, coalesce(%s, current_date), %s, %s, %s, %s) "
        "RETURNING adherence_id",
        (patient_id, ctx.centre_id, body.course_id, body.encounter_id, body.assessed_on, body.adherence, body.method,
         sorted(set(body.barriers)) or None, body.notes))
    out = _adherence(ctx, row["adherence_id"])
    return JSONResponse(out, status_code=201, headers={"ETag": etag(out["row_version"])})


@router.patch("/adherence/{adherence_id}")
def void_adherence(adherence_id: uuid.UUID, body: AdherenceUpdate, if_match: str = Header(...),
                   ctx: Ctx = Depends(ADHERENCE_WRITERS)):
    require_change_reason(ctx)
    _versioned_update(ctx, "clinical.medication_adherence", "adherence_id", adherence_id, if_match,
                      {"status": body.status})
    out = _adherence(ctx, adherence_id)
    return JSONResponse(out, headers={"ETag": etag(out["row_version"])})
