"""Adverse drug reactions and adherence (migration 0012), on patients registered here."""
import uuid
from datetime import date, timedelta

import pytest

from conftest import CENTRE_B

API = "/api/v1"
TODAY = date.today()


def idem():
    return {"Idempotency-Key": uuid.uuid4().hex}


@pytest.fixture
def patient(client, as_user):
    body = {"first_name": "Drug", "last_name": uuid.uuid4().hex[:8], "age_years": 66, "sex": "female"}
    r = client.post(f"{API}/patients", json=body, headers={**as_user("asa"), **idem()})
    assert r.status_code == 201, r.text
    return r.json()["patient_id"]


def prescribe(client, as_user, patient, drug, **dose):
    body = {"drug_code": drug, "dose_quantity": 1, "dose_unit": "mg", "frequency_code": "OD", **dose}
    r = client.post(f"{API}/patients/{patient}/medications", json=body, headers={**as_user("dra"), **idem()})
    assert r.status_code == 201, r.text
    return r.json()["course_id"]


def test_reaction_lifecycle(client, as_user, patient):
    course = prescribe(client, as_user, patient, "RAMIPRIL", dose_quantity=5)
    url = f"{API}/patients/{patient}/adverse-drug-reactions"
    body = {"course_id": course, "reaction_text": "dry cough", "onset_date": str(TODAY - timedelta(days=10)),
            "severity": "mild", "action_taken": "switched", "causality": "probable"}
    assert client.post(url, json=body, headers=as_user("asa")).status_code == 403
    assert client.post(url, json={**body, "drug_code": "RAMIPRIL"}, headers=as_user("nua")).status_code == 400
    r = client.post(url, json=body, headers=as_user("nua"))
    assert r.status_code == 201, r.json()
    adr = r.json()
    assert adr["drug_code"] == "RAMIPRIL" and adr["generic_name"].lower() == "ramipril" and adr["status"] == "active"
    assert adr["recorded_by_name"]

    future = {**body, "onset_date": str(TODAY + timedelta(days=1))}
    r = client.post(url, json=future, headers=as_user("dra"))
    assert r.status_code == 422 and r.json()["code"] == "ADR_FUTURE_ONSET"
    r = client.post(url, json={**body, "course_id": None, "drug_code": "NOPE"}, headers=as_user("dra"))
    assert r.status_code == 422

    # reaction to a drug the patient is not on any more (typed from history)
    r = client.post(url, json={"drug_code": "ATORVASTATIN", "reaction_text": "myalgia with CK 4x ULN",
                               "onset_date": "2025-06-01", "severity": "moderate", "action_taken": "discontinued"},
                    headers=as_user("dra"))
    assert r.status_code == 201 and r.json()["course_id"] is None

    summary = client.get(f"{API}/patients/{patient}/clinical-summary", headers=as_user("asa")).json()
    assert {a["reaction_text"] for a in summary["adverse_drug_reactions"]} == {"dry cough", "myalgia with CK 4x ULN"}

    patch = f"{API}/adverse-drug-reactions/{adr['adr_id']}"
    h = {**as_user("dra"), "If-Match": f'"{adr["row_version"]}"'}
    assert client.patch(patch, json={"status": "resolved"}, headers=h).status_code == 428
    h["X-Change-Reason"] = "Cough settled after switching to losartan"
    r = client.patch(patch, json={"status": "resolved"}, headers=h)
    assert r.status_code == 200, r.json()
    assert r.json()["status"] == "resolved" and r.json()["resolved_on"] == str(TODAY)
    assert client.patch(patch, json={"status": "active"}, headers=h).status_code == 412
    h["If-Match"] = f'"{r.json()["row_version"]}"'
    r = client.patch(patch, json={"resolved_on": str(TODAY - timedelta(days=30))}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "ADR_RESOLVED_BEFORE_ONSET"
    r = client.patch(patch, json={"status": "entered_in_error"}, headers=h)
    assert r.status_code == 200 and r.json()["resolved_on"] is None
    h["If-Match"] = f'"{r.json()["row_version"]}"'
    r = client.patch(patch, json={"status": "active"}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "ADR_ENTERED_IN_ERROR"

    items = client.get(url, headers=as_user("pia")).json()["items"]
    assert [i["reaction_text"] for i in items] == ["myalgia with CK 4x ULN"]
    assert client.get(url, headers=as_user("drb", centre=CENTRE_B)).status_code == 404


def test_reaction_course_must_be_this_patients(client, as_user, patient):
    other = client.post(f"{API}/patients", headers={**as_user("asa"), **idem()},
                        json={"first_name": "Other", "last_name": uuid.uuid4().hex[:8], "age_years": 50, "sex": "male"})
    course = prescribe(client, as_user, other.json()["patient_id"], "RAMIPRIL", dose_quantity=5)
    r = client.post(f"{API}/patients/{patient}/adverse-drug-reactions", headers=as_user("dra"),
                    json={"course_id": course, "reaction_text": "angioedema", "onset_date": str(TODAY),
                          "severity": "severe", "action_taken": "discontinued"})
    assert r.status_code == 422


def test_adherence(client, as_user, patient):
    course = prescribe(client, as_user, patient, "RAMIPRIL", dose_quantity=5)
    url = f"{API}/patients/{patient}/adherence"
    assert client.post(url, json={"adherence": "good"}, headers=as_user("asa")).status_code == 403
    r = client.post(url, json={"adherence": "partial", "method": "self_report", "barriers": ["cost", "cost", "forgetfulness"],
                               "notes": "Misses evening doses"}, headers=as_user("nua"))
    assert r.status_code == 201, r.json()
    overall = r.json()
    assert overall["assessed_on"] == str(TODAY) and overall["barriers"] == ["cost", "forgetfulness"]
    assert overall["course_id"] is None and overall["generic_name"] is None
    r = client.post(url, json={"adherence": "poor", "course_id": course, "method": "pill_count"}, headers=as_user("rca"))
    assert r.status_code == 201 and r.json()["drug_code"] == "RAMIPRIL"
    r = client.post(url, json={"adherence": "good", "assessed_on": str(TODAY + timedelta(days=1))}, headers=as_user("dra"))
    assert r.status_code == 422 and r.json()["code"] == "ADHERENCE_FUTURE"
    r = client.post(url, json={"adherence": "good", "barriers": ["weather"]}, headers=as_user("dra"))
    assert r.status_code == 400

    summary = client.get(f"{API}/patients/{patient}/clinical-summary", headers=as_user("dra")).json()
    assert summary["latest_adherence"]["adherence_id"] == overall["adherence_id"]

    patch = f"{API}/adherence/{overall['adherence_id']}"
    h = {**as_user("nua"), "If-Match": f'"{overall["row_version"]}"', "X-Change-Reason": "Recorded for the wrong patient"}
    r = client.patch(patch, json={"status": "entered_in_error"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "entered_in_error"
    assert client.patch(patch, json={"adherence": "good"}, headers=h).status_code == 400
    items = client.get(url, headers=as_user("asa")).json()["items"]
    assert [i["adherence"] for i in items] == ["poor"]
    assert client.get(f"{API}/patients/{patient}/clinical-summary", headers=as_user("dra")).json()["latest_adherence"] is None
