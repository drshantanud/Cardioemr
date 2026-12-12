"""Study team and export rights managed by the chief investigator (migration 0014)."""
import uuid

from conftest import CENTRE_A

API = "/api/v1"
PI, RCA, DRA = "00000000-0000-0000-0000-0000000000d4", "00000000-0000-0000-0000-0000000000d7", "00000000-0000-0000-0000-0000000000d1"
EXPORT = {"purpose": "Lipid target attainment at 12 months for the annual report",
          "variable_codes": ["ldl_c", "statin_intensity"], "deidentification": "pseudonymised_relative_days",
          "file_format": "csv"}


def idem():
    return {"Idempotency-Key": uuid.uuid4().hex}


def lipid(client, as_user):
    regs = {x["registry_code"]: x for x in client.get(f"{API}/registries", headers=as_user("pia")).json()["items"]}
    return regs["LIPID"]["protocols"][0]["protocol_id"]


def test_chief_investigator_gives_lipid_export_rights(client, as_user):
    pid = lipid(client, as_user)
    url = f"{API}/protocols/{pid}/study-members"
    team = client.get(url, headers=as_user("pia")).json()
    assert team["can_manage"] is True and [m["study_role"] for m in team["items"]] == ["chief_investigator"]
    assert {s["centre_name"] for s in team["sites"]} == {"Pune Main", "Mumbai Cardiology"}
    mine = client.get(url, headers=as_user("rca")).json()
    assert mine["can_manage"] is False and mine["items"] == []

    # no lipid export rights yet
    r = client.post(f"{API}/exports", headers={**as_user("rca"), **idem()}, json={**EXPORT, "protocol_id": pid})
    assert r.status_code == 403

    cands = client.get(f"{url}/candidates", headers=as_user("pia")).json()["items"]
    assert RCA in [c["user_id"] for c in cands]
    assert client.get(f"{url}/candidates", headers=as_user("rca", role="principal_investigator")).status_code in (403, 401)

    assert client.post(url, headers=as_user("pia"), json={"user_id": PI, "study_role": "data_manager"}).status_code == 422
    assert client.post(url, headers=as_user("pia"), json={"user_id": RCA, "study_role": "chief_investigator"}).status_code == 400
    r = client.post(url, headers=as_user("pia"), json={"user_id": RCA, "study_role": "data_manager", "can_export": True,
                                                        "centre_ids": [str(uuid.uuid4())]})
    assert r.status_code == 422 and r.json()["code"] == "MEMBERSHIP_CENTRE"
    r = client.post(url, headers=as_user("pia"), json={"user_id": RCA, "study_role": "data_manager", "can_export": True,
                                                        "centre_ids": [CENTRE_A]})
    assert r.status_code == 201, r.json()
    m = r.json()
    assert m["approved_by_name"] == "PI A" and m["in_force"] and m["centre_ids"] == [CENTRE_A]
    r = client.post(url, headers=as_user("pia"), json={"user_id": RCA, "study_role": "data_manager"})
    assert r.status_code == 409 and r.json()["code"] == "MEMBERSHIP_EXISTS"

    # the coordinator now requests a lipid export; the coordinator sees their own membership
    r = client.post(f"{API}/exports", headers={**as_user("rca"), **idem()}, json={**EXPORT, "protocol_id": pid})
    assert r.status_code == 201, r.text
    assert [x["study_role"] for x in client.get(url, headers=as_user("rca")).json()["items"]] == ["data_manager"]

    patch = f"{API}/study-members/{m['membership_id']}"
    h = {**as_user("pia"), "If-Match": f'"{m["row_version"]}"'}
    assert client.patch(patch, headers=h, json={"can_export": False}).status_code == 428
    h["X-Change-Reason"] = "Export rights for the annual report only"
    r = client.patch(patch, headers=h, json={"can_export": False, "all_centres": True})
    assert r.status_code == 200 and r.json()["can_export"] is False and r.json()["centre_ids"] is None
    r2 = client.post(f"{API}/exports", headers={**as_user("rca"), **idem()}, json={**EXPORT, "protocol_id": pid})
    assert r2.status_code == 403
    h["If-Match"] = f'"{r.json()["row_version"]}"'
    r = client.patch(patch, headers=h, json={"status": "revoked"})
    assert r.status_code == 200 and r.json()["in_force"] is False
    h["If-Match"] = f'"{r.json()["row_version"]}"'
    r = client.patch(patch, headers=h, json={"can_export": True})
    assert r.status_code == 409 and r.json()["code"] == "MEMBERSHIP_REVOKED"

    # the chief investigator's own row is not theirs to change
    ci = next(x for x in client.get(url, headers=as_user("pia")).json()["items"] if x["study_role"] == "chief_investigator")
    r = client.patch(f"{API}/study-members/{ci['membership_id']}", json={"can_export": False},
                     headers={**as_user("pia"), "If-Match": f'"{ci["row_version"]}"', "X-Change-Reason": "test"})
    assert r.status_code == 403


def test_only_the_chief_investigator_manages(client, as_user):
    pid = lipid(client, as_user)
    r = client.post(f"{API}/protocols/{pid}/study-members", headers=as_user("rca"),
                    json={"user_id": DRA, "study_role": "monitor"})
    assert r.status_code == 403
    r = client.get(f"{API}/protocols/{pid}/study-members", headers=as_user("dra"))
    assert r.status_code == 200 and r.json()["can_manage"] is False
