"""Study team: who has study access to a registry protocol, and export rights (migration 0014).

The chief investigator of a protocol, acting as principal investigator, adds
members (any study role but chief investigator), gives or removes export
rights, limits them to some participating centres, sets an end date, or
revokes them.  Nobody changes their own membership.  Other users see only
their own membership."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..context import Ctx, etag, require_change_reason, roles
from ..errors import Problem
from .enrolment import _jsonable, _versioned_update

router = APIRouter(tags=["Exports"])
READERS = roles("clinician", "research_coordinator", "principal_investigator")
PI = roles("principal_investigator")

StudyRole = Literal["co_investigator", "statistician", "data_manager", "adjudicator", "monitor"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewMember(Strict):
    user_id: uuid.UUID
    study_role: StudyRole
    can_export: bool = False
    centre_ids: list[uuid.UUID] | None = Field(None, min_length=1, max_length=200,
                                               description="Empty for every participating centre")
    valid_to: date | None = None


class MemberUpdate(Strict):
    can_export: bool | None = None
    centre_ids: list[uuid.UUID] | None = Field(None, min_length=1, max_length=200)
    all_centres: bool | None = Field(None, description="true sets the membership back to every participating centre")
    valid_to: date | None = None
    status: Literal["revoked"] | None = None


MEMBER_SELECT = """
    SELECT m.membership_id, m.protocol_id, m.user_id, u.full_name, u.email::text AS email, m.study_role,
           m.can_export, m.centre_scope AS centre_ids, m.valid_from, m.valid_to, m.status,
           m.approved_by, a.full_name AS approved_by_name, m.created_at, m.updated_at, m.row_version,
           (m.status = 'active' AND current_date >= m.valid_from
            AND (m.valid_to IS NULL OR current_date <= m.valid_to)) AS in_force
      FROM registry.study_memberships m
      LEFT JOIN iam.users u ON u.user_id = m.user_id LEFT JOIN iam.users a ON a.user_id = m.approved_by """


def _protocol(ctx: Ctx, protocol_id) -> None:
    if ctx.one("SELECT 1 FROM registry.registry_protocols WHERE protocol_id = %s", (protocol_id,)) is None:
        raise Problem(404, "NOT_FOUND", "Protocol not found")


def _is_ci(ctx: Ctx, protocol_id) -> bool:
    return ctx.one("SELECT app.is_chief_investigator(%s) AS ok", (protocol_id,))["ok"]


def _member(ctx: Ctx, membership_id) -> dict:
    row = ctx.one(MEMBER_SELECT + "WHERE m.membership_id = %s", (membership_id,))
    if row is None:
        raise Problem(404, "NOT_FOUND", "Membership not found")
    return _jsonable(row)


@router.get("/protocols/{protocol_id}/study-members")
def list_members(protocol_id: uuid.UUID, include_revoked: bool = False, ctx: Ctx = Depends(READERS)):
    _protocol(ctx, protocol_id)
    where = "" if include_revoked else " AND m.status = 'active'"
    rows = ctx.all(MEMBER_SELECT + f"WHERE m.protocol_id = %s{where} "
                   "ORDER BY (m.study_role = 'chief_investigator') DESC, m.status, u.full_name", (protocol_id,))
    sites = ctx.all("SELECT * FROM app.protocol_site_names(%s)", (protocol_id,))
    return {"can_manage": _is_ci(ctx, protocol_id), "sites": _jsonable(sites), "items": _jsonable(rows)}


@router.get("/protocols/{protocol_id}/study-members/candidates")
def list_candidates(protocol_id: uuid.UUID, ctx: Ctx = Depends(PI)):
    _protocol(ctx, protocol_id)
    if not _is_ci(ctx, protocol_id):
        raise Problem(403, "FORBIDDEN", "Only the chief investigator of this protocol manages its study team")
    return {"items": _jsonable(ctx.all("SELECT * FROM app.study_team_candidates(%s)", (protocol_id,)))}


@router.post("/protocols/{protocol_id}/study-members", status_code=201)
def add_member(protocol_id: uuid.UUID, body: NewMember, ctx: Ctx = Depends(PI)):
    _protocol(ctx, protocol_id)
    if not _is_ci(ctx, protocol_id):
        raise Problem(403, "FORBIDDEN", "Only the chief investigator of this protocol manages its study team")
    if body.user_id == ctx.user_id:
        raise Problem(422, "VALIDATION_FAILED", "You cannot change your own study access")
    if body.user_id not in {r["user_id"] for r in ctx.all("SELECT user_id FROM app.study_team_candidates(%s)",
                                                          (protocol_id,))}:
        raise Problem(422, "VALIDATION_FAILED", "This person has no active role at a participating centre")
    row = ctx.one(
        "INSERT INTO registry.study_memberships (user_id, protocol_id, study_role, centre_scope, can_export, "
        "valid_to, approved_by) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING membership_id",
        (body.user_id, protocol_id, body.study_role, sorted(set(body.centre_ids)) if body.centre_ids else None,
         body.can_export, body.valid_to, ctx.user_id))
    out = _member(ctx, row["membership_id"])
    return JSONResponse(out, status_code=201, headers={"ETag": etag(out["row_version"])})


@router.patch("/study-members/{membership_id}")
def change_member(membership_id: uuid.UUID, body: MemberUpdate, if_match: str = Header(...),
                  ctx: Ctx = Depends(PI)):
    require_change_reason(ctx)
    current = _member(ctx, membership_id)
    if not _is_ci(ctx, current["protocol_id"]):
        raise Problem(403, "FORBIDDEN", "Only the chief investigator of this protocol manages its study team")
    if current["user_id"] == str(ctx.user_id) or current["study_role"] == "chief_investigator":
        raise Problem(403, "FORBIDDEN", "A chief investigator's own access is changed by a platform administrator")
    changes = body.model_dump(exclude_unset=True, exclude={"centre_ids", "all_centres"})
    if body.all_centres:
        changes["centre_scope"] = None
    elif body.centre_ids:
        changes["centre_scope"] = sorted(set(body.centre_ids))
    if not changes:
        raise Problem(400, "VALIDATION_FAILED", "Nothing to change")
    changes["approved_by"] = ctx.user_id
    _versioned_update(ctx, "registry.study_memberships", "membership_id", membership_id, if_match, changes)
    out = _member(ctx, membership_id)
    return JSONResponse(out, headers={"ETag": etag(out["row_version"])})
