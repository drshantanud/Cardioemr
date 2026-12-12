"""Printable prescription (migration 0013), on a patient registered here."""
import uuid

API = "/api/v1"


def idem():
    return {"Idempotency-Key": uuid.uuid4().hex}


def test_prescription_from_a_consultation(client, as_user, db_admin):
    r = client.post(f"{API}/patients", headers={**as_user("asa"), **idem()},
                    json={"first_name": "Print", "last_name": uuid.uuid4().hex[:8], "age_years": 70, "sex": "male",
                          "mobile": "9876501234"})
    patient = r.json()["patient_id"]
    # taking amlodipine from before; this visit starts bisoprolol, stops amlodipine, records a diagnosis
    r = client.post(f"{API}/patients/{patient}/medications", headers={**as_user("dra"), **idem()},
                    json={"drug_code": "AMLODIPINE", "dose_quantity": 1, "strength": 5, "frequency_code": "OD",
                          "prescriber_source": "external"})
    assert r.status_code == 201, r.text
    amlodipine = r.json()["course_id"]
    r = client.post(f"{API}/patients/{patient}/encounters", json={"encounter_type": "follow_up"},
                    headers={**as_user("dra"), **idem()})
    enc = r.json()
    eid = enc["encounter_id"]
    r = client.post(f"{API}/patients/{patient}/medications", headers={**as_user("dra"), **idem()},
                    json={"drug_code": "BISOPROLOL", "dose_quantity": 1, "strength": 2.5, "strength_label": "2.5 mg",
                          "frequency_code": "OD", "duration_days": 30, "instructions": "after breakfast",
                          "encounter_id": eid})
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/medication-courses/{amlodipine}/events", headers=as_user("dra"),
                    json={"event_type": "discontinue", "reason_text": "ankle oedema", "encounter_id": eid})
    assert r.status_code in (200, 201), r.text
    r = client.post(f"{API}/patients/{patient}/diagnoses", headers=as_user("dra"),
                    json={"concept_code": "DX_HTN", "encounter_id": eid, "diagnosis_role": "final", "certainty": "confirmed"})
    assert r.status_code == 201, r.text
    r = client.put(f"{API}/encounters/{eid}", headers={**as_user("dra"), "If-Match": f'"{enc["row_version"]}"'},
                   json={"note": {"plan": "Home BP log twice daily.", "lifestyle_advice": "Salt under 5 g a day",
                                  "follow_up_date": "2027-01-15"}})
    assert r.status_code == 200, r.text
    enc = r.json()

    url = f"{API}/encounters/{eid}/prescription"
    r = client.get(url, headers=as_user("asa"))
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["status"] == "draft" and p["is_valid"] is False
    assert p["prescriber"] == {"full_name": "Dr A", "qualifications": "MD, DM (Cardiology)",
                               "professional_reg_no": "MMC 2009/04/1234"}
    assert p["centre"]["centre_name"] == "Pune Main" and p["centre"]["address"].endswith("Pune 411004")
    assert p["patient"]["age_years"] == 70 and p["patient"]["sex"] == "male"
    assert [m["generic_name"] for m in p["medicines"]] == ["Bisoprolol"]
    bis = p["medicines"][0]
    assert bis["strength_label"] == "2.5 mg" and bis["frequency_code"] == "OD" and bis["duration_days"] == 30
    assert bis["instructions"] == "after breakfast" and bis["changed_here"] is True
    assert p["stopped"] == [{"generic_name": "Amlodipine", "action": "stopped", "reason": "ankle oedema"}]
    assert [d["text"] for d in p["diagnoses"]] and p["advice"]["lifestyle_advice"] == "Salt under 5 g a day"
    assert "plan" not in p["advice"]                   # the clinical plan stays in the record
    assert p["follow_up_date"] == "2027-01-15"

    r = client.post(f"{API}/encounters/{eid}/sign", headers={**as_user("dra"), "If-Match": f'"{enc["row_version"]}"'})
    assert r.status_code == 200, r.text
    p = client.get(url, headers=as_user("nua")).json()
    assert p["is_valid"] is True and p["signed_at"]
    n = db_admin.execute("SELECT count(*) FROM audit.access_log WHERE access_type = 'prescription_print' "
                         "AND entity_id = %s", (eid,)).fetchone()[0]
    assert n == 2
    assert client.get(url, headers=as_user("drb", centre="00000000-0000-0000-0000-00000000c0b1")).status_code == 404
