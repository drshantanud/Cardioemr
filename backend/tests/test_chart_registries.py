"""Prefill from the chart, HF GDMT, lipid targets and PCI entry, for the charted
patient 2 in fixtures.sql (female, born 1958-07-02, HFrEF on three pillars)."""
import uuid
import pytest

from conftest import CENTRE_B

API = "/api/v1"
PATIENT2 = "10000000-0000-0000-0000-000000000002"
CONSENT = {"HF": "15000000-0000-0000-0000-000000000012", "LIPID": "15000000-0000-0000-0000-000000000013",
           "CAD": "15000000-0000-0000-0000-000000000014"}
DETAILS = {
    "HF": {"registry_code": "HF", "hf_status_at_enrolment": "prevalent", "primary_aetiology": "ischaemic",
           "baseline_lvef": 30, "baseline_phenotype": "HFrEF"},
    "LIPID": {"registry_code": "LIPID", "prevention_type": "secondary", "categories": ["established_cad", "diabetes"],
              "baseline_ldl_kind": "untreated", "baseline_ldl_mg_dl": 160, "baseline_on_llt": False},
    "CAD": {"registry_code": "CAD", "presentation": "chronic_coronary_syndrome",
            "categories": ["chronic_coronary_syndrome"], "index_event_date": "2026-11-20"},
}
state: dict = {}


def code(r):
    return r.json().get("code")


def values(prefill: dict) -> dict:
    return {v["variable_code"]: v for v in prefill["filled"]}


def form_values(client, as_user, assessment_id) -> dict:
    r = client.get(f"{API}/assessments/{assessment_id}", headers=as_user("dra"))
    assert r.status_code == 200, r.json()
    return {i["definition"]["variable_code"]: i["value"] for i in r.json()["variables"] if i["value"]}


def enrol_and_open_baseline(client, as_user, idem, registry: str) -> dict:
    regs = {x["registry_code"]: x for x in client.get(f"{API}/registries", headers=as_user("dra")).json()["items"]}
    protocol = regs[registry]["protocols"][0]["protocol_id"]
    r = client.post(f"{API}/enrolments", json={"patient_id": PATIENT2, "protocol_id": protocol},
                    headers={**as_user("dra"), **idem()})
    assert r.status_code == 201, r.json()
    eid, tag = r.json()["enrolment_id"], r.headers["etag"]
    r = client.put(f"{API}/enrolments/{eid}/eligibility", json={"eligibility_status": "eligible",
                         "checklist": [{"criterion_code": "diagnosis", "answer": "yes"}]},
                   headers={**as_user("dra"), "If-Match": tag})
    assert r.status_code == 200, r.json()
    r = client.post(f"{API}/enrolments/{eid}/enrol",
                    json={"index_date": "2026-11-20", "consent_id": CONSENT[registry], "details": DETAILS[registry]},
                    headers={**as_user("dra"), "If-Match": r.headers["etag"]})
    assert r.status_code == 200, r.json()
    r = client.post(f"{API}/enrolments/{eid}/assessments",
                    json={"visit_code": "BL", "assessment_type": "baseline", "assessment_date": "2026-11-21",
                          "prefill": True}, headers={**as_user("dra"), **idem()})
    assert r.status_code == 201, r.json()
    return r.json()


# --- prefill -----------------------------------------------------------------------

def test_hf_baseline_prefills_from_chart(client, as_user, idem):
    a = enrol_and_open_baseline(client, as_user, idem, "HF")
    state["hf_assessment"] = a["assessment_id"]
    v = values(a["prefill"])
    assert v["sex"]["value"] == "female" and v["sex"]["source_table"] == "clinical.patient_registrations"
    assert v["age_at_index"]["value"] == 68
    # vitals: the visit-day reading, not the October one
    assert v["systolic_bp"]["value"] == 108 and v["heart_rate"]["value"] == 64
    assert v["systolic_bp"]["source_row_id"] == "17000000-0000-0000-0000-000000000021"
    assert v["weight_kg"]["value"] == 64.0 and v["bmi"]["value"] == 25.6
    assert v["lvef"]["value"] == 30 and v["lvef"]["source_table"] == "clinical.echo_reports"
    assert v["nt_probnp"]["value"] == 1850 and v["potassium"]["value"] == 4.8
    assert round(v["egfr"]["value"]) == 61          # CKD-EPI 2021: female, 68 y, creatinine 1.0 mg/dL
    assert v["nyha_class"]["value"] == "III" and v["jvp_raised"]["value"] is True
    assert v["has_diabetes"]["value"] is True and v["has_af"]["value"] is False   # AF only suspected
    assert v["rasi_pct_target"]["value"] == 25 and v["bb_pct_target"]["value"] == 50
    assert v["bb_drug"]["value"] == "CARVEDILOL" and v["sglt2i_dose_status"]["value"] == "at_target"
    assert v["mra_prescribed"]["value"] is False and v["gdmt_pillars_prescribed"]["value"] == 3
    assert all(x["verification_status"] == "unverified" and x["source_kind"] in ("emr_derived", "calculated")
               for x in a["prefill"]["filled"])
    reasons = {s["reason"] for s in a["prefill"]["skipped"]}
    assert "not_automated_yet" in reasons and "rejected_by_validation" not in reasons


def test_prefill_never_overwrites(client, as_user):
    aid = state["hf_assessment"]
    r = client.put(f"{API}/assessments/{aid}/values", json={"values": [{"variable_code": "lvef", "value": 33}]},
                   headers=as_user("dra"))
    assert r.status_code == 412                      # lvef was prefilled: changing it needs its row_version
    r = client.post(f"{API}/assessments/{aid}/prefill", headers=as_user("rca"))
    assert r.status_code == 200 and r.json()["filled"] == []
    skipped = {s["variable_code"]: s["reason"] for s in r.json()["skipped"]}
    assert skipped["lvef"] == "already_filled" and skipped["sex"] == "already_filled"
    r = client.post(f"{API}/assessments/{aid}/prefill", headers=as_user("nua"))
    assert r.status_code == 403


# --- HF GDMT -----------------------------------------------------------------------

def test_gdmt_live_and_stored(client, as_user):
    aid = state["hf_assessment"]
    r = client.get(f"{API}/assessments/{aid}/hf/gdmt", headers=as_user("dra"))
    assert r.status_code == 200, r.json()
    g = r.json()
    p = {x["pillar"]: x for x in g["pillars"]}
    assert g["hf_phenotype"] == "HFrEF" and g["stored"] is False and g["rule_set_status"] == "active"
    assert p["RASI"]["drug_code"] == "SACUBITRIL_VALSARTAN" and p["RASI"]["pct_of_target"] == 25
    assert p["BB"]["dose_status"] == "below_target_uptitrating" and p["BB"]["last_titration_date"] == "2026-11-05"
    assert p["MRA"]["dose_status"] == "not_prescribed" and p["SGLT2I"]["dose_status"] == "at_target"
    assert g["pillars_on_treatment"] == 3 and g["pillars_at_target"] == 1

    body = {"reasons": [{"pillar": "BB", "reason_code": "hypotension"},
                        {"pillar": "MRA", "reason_code": "hyperkalaemia"}]}
    r = client.put(f"{API}/assessments/{aid}/hf/gdmt", json=body, headers=as_user("dra"))
    assert r.status_code == 200, r.json()
    p = {x["pillar"]: x for x in r.json()["pillars"]}
    assert r.json()["stored"] is True
    assert p["BB"]["dose_status"] == "below_target_max_tolerated" and p["BB"]["reasons"] == ["hypotension"]
    assert p["MRA"]["dose_status"] == "not_prescribed" and p["MRA"]["reasons"] == ["hyperkalaemia"]


def test_gdmt_reasons_are_append_only_and_checked(client, as_user, db_admin):
    aid = state["hf_assessment"]
    url = f"{API}/assessments/{aid}/hf/gdmt"
    r = client.put(url, json={"reasons": [{"pillar": "MRA", "reason_code": "hyperkalaemia"}]}, headers=as_user("dra"))
    assert r.status_code == 409 and r.json()["errors"][0]["field"] == "BB.hypotension"
    r = client.put(url, json={"reasons": [{"pillar": "RASI", "reason_code": "other"}]}, headers=as_user("dra"))
    assert r.status_code == 400
    r = client.put(url, json={"reasons": [{"pillar": "BB", "reason_code": "hypotension"},
                                          {"pillar": "MRA", "reason_code": "hyperkalaemia"},
                                          {"pillar": "RASI", "reason_code": "titration_in_progress"}]},
                   headers=as_user("rca"))
    assert r.status_code == 200
    row = db_admin.execute("SELECT pillars_eligible, pillars_prescribed, pillars_at_target FROM "
                           "registry.hf_assessment_data WHERE assessment_id = %s", (aid,)).fetchone()
    assert row == (4, 3, 1)


def test_gdmt_only_for_hf(client, as_user, idem):
    a = enrol_and_open_baseline(client, as_user, idem, "LIPID")
    state["lipid_assessment"] = a["assessment_id"]
    v = values(a["prefill"])
    assert v["ldl_c"]["value"] == 88 and v["ldl_method"]["value"] == "direct"
    assert v["lipid_test_date"]["value"] == "2026-11-18"
    assert v["statin_daily_dose"]["value"] == 40 and v["has_diabetes"]["value"] is True
    assert v["non_hdl_c"]["value"] == 108
    assert v["statin_drug"]["value"] == "ATORVASTATIN" and v["statin_intensity"]["value"] == "high"
    r = client.get(f"{API}/assessments/{a['assessment_id']}/hf/gdmt", headers=as_user("dra"))
    assert r.status_code == 409


def test_lipid_visit_prefills_adherence(client, as_user, idem):
    """Latest adherence in the 90 days before the visit, of all medicines or of a lipid-lowering one; worst wins."""
    from datetime import date, timedelta
    today = date.today()
    statin = "1a000000-0000-0000-0000-000000000007"
    for body in ({"adherence": "good", "assessed_on": str(today - timedelta(days=1))},
                 {"adherence": "good", "assessed_on": str(today - timedelta(days=1)), "course_id": statin},
                 {"adherence": "poor", "assessed_on": str(today - timedelta(days=200)), "course_id": statin}):
        r = client.post(f"{API}/patients/{PATIENT2}/adherence", json=body, headers=as_user("nua"))
        assert r.status_code == 201, r.json()
    r = client.post(f"{API}/patients/{PATIENT2}/adherence", headers=as_user("rca"),
                    json={"adherence": "partial", "course_id": statin, "assessed_on": str(today - timedelta(days=1)),
                          "method": "pill_count", "barriers": ["side_effects"]})
    assert r.status_code == 201
    enrolment = client.get(f"{API}/assessments/{state['lipid_assessment']}", headers=as_user("dra")).json()["enrolment_id"]
    r = client.post(f"{API}/enrolments/{enrolment}/assessments", headers={**as_user("dra"), **idem()},
                    json={"visit_code": "W6_12", "assessment_type": "scheduled", "assessment_date": str(today),
                          "prefill": True})
    assert r.status_code == 201, r.json()
    v = values(r.json()["prefill"])
    assert v["adherence"]["value"] == "partial" and v["adherence"]["source_table"] == "clinical.medication_adherence"


# --- lipid targets -----------------------------------------------------------------

def test_lipid_targets_under_both_guidelines(client, as_user):
    url = f"{API}/assessments/{state['lipid_assessment']}/lipid/targets"
    r = client.get(url, headers=as_user("dra"))
    assert r.json()["items"] == []
    assert {g["rule_set_code"]: g["is_primary"] for g in r.json()["guidelines"]} == {"ESC_EAS_2019": True,
                                                                                    "LAI_2020": False}
    esc_cats = {c["risk_category"]: c["ldl_target_mg_dl"] for c in r.json()["guidelines"][0]["categories"]
                } if r.json()["guidelines"][0]["rule_set_code"] == "ESC_EAS_2019" else {}
    assert esc_cats.get("very_high") == 55 and esc_cats.get("extreme") == 40
    body = {"categories": [{"rule_set_code": "ESC_EAS_2019", "risk_category": "very_high"},
                           {"rule_set_code": "LAI_2020", "risk_category": "extreme_a"}]}
    r = client.put(url, json=body, headers=as_user("dra"))
    assert r.status_code == 200, r.json()
    rows = {x["rule_set_code"]: x for x in r.json()["items"]}
    esc, lai = rows["ESC_EAS_2019"], rows["LAI_2020"]
    assert esc["is_primary"] and esc["ldl_target_mg_dl"] == 55 and esc["ldl_mg_dl"] == 88
    assert esc["ldl_pct_reduction"] == 45 and esc["target_met"] is False
    assert lai["ldl_target_mg_dl"] == 50 and lai["target_met"] is False and lai["rule_set_status"] == "active"
    # the panel fills the form's own risk-category and target questions
    assert set(r.json()["form_values"]) == {"risk_category", "ldl_target", "lai_risk_category", "ldl_target_lai"}
    form = form_values(client, as_user, state["lipid_assessment"])
    assert form["risk_category"]["value"] == "very_high" and form["risk_category"]["source_kind"] == "entered"
    assert form["ldl_target"]["value"] == 55 and form["ldl_target"]["source_kind"] == "calculated"
    assert form["ldl_target"]["source_table"] == "registry.lipid_target_attainment"
    assert form["lai_risk_category"]["value"] == "extreme_a" and form["ldl_target_lai"]["value"] == 50
    assert form["ldl_guideline"]["value"] == "ESC_EAS_2019 v1"         # filled by prefill
    r = client.put(url, json=body, headers=as_user("dra"))              # saving the same again changes nothing
    assert r.status_code == 200 and r.json()["form_values"] == []


def test_lipid_target_errors(client, as_user):
    url = f"{API}/assessments/{state['lipid_assessment']}/lipid/targets"
    r = client.put(url, json={"categories": [{"rule_set_code": "LAI_2020", "risk_category": "nonsense"}]},
                   headers=as_user("dra"))
    assert r.status_code == 428                      # changing a saved category needs a reason first
    r = client.put(url, json={"categories": [{"rule_set_code": "LAI_2020", "risk_category": "nonsense"}]},
                   headers=as_user("dra", x_change_reason="Recategorised after review"))
    assert r.status_code == 422 and code(r) == "RISK_CATEGORY_UNKNOWN"
    r = client.put(url, json={"categories": [{"rule_set_code": "NCEP_ATP3", "risk_category": "high"}]},
                   headers=as_user("dra"))
    assert r.status_code == 422 and code(r) == "VALIDATION_FAILED"
    r = client.put(url, json={"categories": [{"rule_set_code": "LAI_2020", "risk_category": "very_high"}]},
                   headers=as_user("dra", x_change_reason="Recategorised after review"))
    assert r.status_code == 200, r.json()
    lai = next(x for x in r.json()["items"] if x["rule_set_code"] == "LAI_2020")
    assert lai["risk_category"] == "very_high" and lai["ldl_target_mg_dl"] == 50
    form = form_values(client, as_user, state["lipid_assessment"])
    assert form["lai_risk_category"]["value"] == "very_high" and form["ldl_target_lai"]["value"] == 50


def test_lipid_panel_respects_an_answer_typed_on_the_form(client, as_user):
    aid = state["lipid_assessment"]
    url = f"{API}/assessments/{aid}/lipid/targets"
    r = client.put(f"{API}/assessments/{aid}/values", headers=as_user("dra", x_change_reason="Typed on the form"),
                   json={"values": [{"variable_code": "risk_category", "value": "high",
                                     "row_version": form_values(client, as_user, aid)["risk_category"]["row_version"]}]})
    assert r.status_code == 200, r.json()
    body = {"categories": [{"rule_set_code": "ESC_EAS_2019", "risk_category": "very_high"}]}
    r = client.put(url, json=body, headers=as_user("dra"))
    assert r.status_code == 428 and r.json()["detail"] == "risk_category"
    assert form_values(client, as_user, aid)["risk_category"]["value"] == "high"     # nothing half-written
    r = client.put(url, json=body, headers=as_user("dra", x_change_reason="Panel category is the reviewed one"))
    assert r.status_code == 200 and r.json()["form_values"] == ["risk_category"]
    v = form_values(client, as_user, aid)["risk_category"]
    assert v["value"] == "very_high" and v["verification_status"] == "unverified"


def test_cad_baseline_antiplatelets(client, as_user, idem):
    a = enrol_and_open_baseline(client, as_user, idem, "CAD")
    state["cad_assessment"] = a["assessment_id"]
    v = values(a["prefill"])
    skipped = {s["variable_code"]: s["reason"] for s in a["prefill"]["skipped"]}
    # no PCI on file yet, and the 30-day window is still open: nothing is guessed
    assert skipped["index_pci_done"] == "no_source_in_window" and skipped["pci_lesions_treated"] == "no_source_in_window"
    assert v["on_dapt"]["value"] is True and v["p2y12_agent"]["value"] == "clopidogrel"
    assert v["on_aspirin"]["value"] is True and v["on_acei_arb_arni"]["value"] is True


# --- PCI ---------------------------------------------------------------------------

PCI = {"procedure_date": "2026-11-20", "indication": "chronic_coronary_syndrome", "urgency": "elective",
       "access_site": "radial", "imaging_guidance": "IVUS", "procedural_success": True, "complications": ["none"],
       "lesions": [
           {"lesion_number": 1, "vessel": "LAD", "segment_code": "6", "lesion_type_acc_aha": "B2",
            "lesion_length_mm": 28, "reference_diameter_mm": 3.0, "pre_stenosis_pct": 90, "pre_timi_flow": 3,
            "is_bifurcation": True, "medina": "1,1,0", "bifurcation_technique": "provisional",
            "lesion_preparation": ["predilatation"], "final_timi_flow": 3, "residual_stenosis_pct": 0,
            "treatment": "stent",
            "stents": [{"sequence_number": 1, "device_text": "Generic DES", "diameter_mm": 3.0, "length_mm": 32},
                       {"sequence_number": 2, "device_text": "Generic DES", "diameter_mm": 3.5, "length_mm": 12}]},
           {"lesion_number": 2, "vessel": "RCA", "pre_stenosis_pct": 75, "treatment": "POBA", "final_timi_flow": 3}]}


def test_pci_create_and_read(client, as_user, idem):
    url = f"{API}/patients/{PATIENT2}/pci-procedures"
    assert client.post(url, json=PCI, headers={**as_user("nua"), **idem()}).status_code == 403
    bad = {**PCI, "lesions": [{**PCI["lesions"][0], "medina": None}]}
    r = client.post(url, json=bad, headers={**as_user("dra"), **idem()})
    assert r.status_code == 400
    key = idem()
    r = client.post(url, json=PCI, headers={**as_user("dra"), **key})
    assert r.status_code == 201, r.json()
    again = client.post(url, json=PCI, headers={**as_user("dra"), **key})
    assert again.json()["procedure_id"] == r.json()["procedure_id"]
    p = r.json()
    state["pci"], state["pci_etag"] = p["procedure_id"], r.headers["etag"]
    assert [l["vessel"] for l in p["lesions"]] == ["LAD", "RCA"]
    assert [s["length_mm"] for s in p["lesions"][0]["stents"]] == [32, 12] and p["lesions"][1]["stents"] == []
    r = client.get(f"{API}/pci-procedures/{state['pci']}", headers=as_user("nua"))
    assert r.status_code == 200 and r.json()["lesions"][0]["medina"] == "1,1,0"
    assert client.get(f"{API}/pci-procedures/{state['pci']}", headers=as_user("drb", centre=CENTRE_B)).status_code == 404
    r = client.get(url, headers=as_user("rca"))
    assert [x["procedure_id"] for x in r.json()["items"]] == [state["pci"]]


def test_pci_replace(client, as_user):
    url = f"{API}/pci-procedures/{state['pci']}"
    changed = {**PCI, "lesions": [
        {**PCI["lesions"][0], "stents": [PCI["lesions"][0]["stents"][0],
                                         {**PCI["lesions"][0]["stents"][1], "diameter_mm": 3.25}]},
        PCI["lesions"][1],
        {"lesion_number": 3, "vessel": "LCX", "treatment": "DCB"}]}
    r = client.put(url, json=changed, headers={**as_user("dra"), "If-Match": state["pci_etag"]})
    assert r.status_code == 428                      # a final procedure changes only with a reason
    h = as_user("dra", x_change_reason="Post-dilatation balloon size corrected")
    r = client.put(url, json=changed, headers={**h, "If-Match": '"99"'})
    assert r.status_code == 412
    r = client.put(url, json={**PCI, "lesions": [PCI["lesions"][0]]}, headers={**h, "If-Match": state["pci_etag"]})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "lesion 2"
    r = client.put(url, json=changed, headers={**h, "If-Match": state["pci_etag"]})
    assert r.status_code == 200, r.json()
    p = r.json()
    assert p["row_version"] > int(state["pci_etag"].strip('"'))
    assert p["lesions"][0]["stents"][1]["diameter_mm"] == 3.25 and p["lesions"][2]["vessel"] == "LCX"
    assert len({s["stent_id"] for s in p["lesions"][0]["stents"]}) == 2


def test_cad_baseline_prefills_the_index_pci(client, as_user):
    """After test_pci_replace: one final PCI on the index date with an LAD bifurcation (two typed stents,
    32 mm x 3.0 and 12 mm x 3.25), RCA balloon only (TIMI 3) and LCX drug-coated balloon (no TIMI recorded)."""
    aid = state["cad_assessment"]
    r = client.post(f"{API}/assessments/{aid}/prefill", headers=as_user("rca"))
    assert r.status_code == 200, r.json()
    v = values(r.json())
    skipped = {s["variable_code"]: s["reason"] for s in r.json()["skipped"]}
    assert v["index_pci_done"]["value"] is True
    assert v["index_pci_done"]["source_table"] == "clinical.pci_procedures"
    assert v["index_pci_done"]["source_row_id"] == state["pci"]
    assert v["pci_date"]["value"] == "2026-11-20" and v["pci_indication"]["value"] == "chronic_coronary_syndrome"
    assert v["pci_urgency"]["value"] == "elective" and v["pci_access_site"]["value"] == "radial"
    assert v["pci_imaging"]["value"] == "IVUS" and v["pci_physiology"]["value"] == "none"
    assert v["pci_success"]["value"] is True and v["pci_complications"]["value"] == ["none"]
    assert v["pci_vessels_treated"]["value"] == ["LAD", "LCX", "RCA"]
    assert v["pci_lesions_treated"]["value"] == 3 and v["pci_stents_count"]["value"] == 2
    assert v["pci_total_stent_length_mm"]["value"] == 44 and v["pci_min_stent_diameter_mm"]["value"] == 3.0
    assert v["pci_bifurcation_treated"]["value"] is True and v["pci_cto_treated"]["value"] is False
    assert all(x["verification_status"] == "unverified" for x in r.json()["filled"])
    # typed stents have no known device type, and the LCX lesion has no final TIMI flow: left for a person
    assert skipped["pci_device_types"] == "no_source_in_window"
    assert skipped["pci_final_timi3"] == "no_source_in_window"


def test_stent_catalogue(client, as_user, idem, db_admin):
    r = client.get(f"{API}/stent-devices", headers=as_user("nua"))
    assert r.status_code == 200
    items = r.json()["items"]
    names = [d["platform_name"] for d in items]
    assert names[:3] == ["XIENCE Skypoint", "Onyx Frontier", "Ultimaster Nagomi"] and len(items) >= 9
    orsiro = next(d for d in items if d["platform_name"] == "Orsiro")
    assert orsiro["manufacturer"] == "Biotronik" and orsiro["drug"] == "sirolimus"
    assert orsiro["display_name"] == "Orsiro (Biotronik)" and orsiro["review_status"] == "verified"

    lesion = {**PCI["lesions"][0], "stents": [
        {"sequence_number": 1, "stent_device_id": orsiro["stent_device_id"], "diameter_mm": 3.0, "length_mm": 30},
        {"sequence_number": 2, "device_text": "Yukon Choice PC", "diameter_mm": 3.5, "length_mm": 12}]}
    body = {**PCI, "lesions": [lesion]}
    url = f"{API}/patients/{PATIENT2}/pci-procedures"
    r = client.post(url, json=body, headers={**as_user("dra"), **idem()})
    assert r.status_code == 201, r.json()
    stents = r.json()["lesions"][0]["stents"]
    assert stents[0]["device_name"] == "Orsiro (Biotronik)" and stents[0]["device_type"] == "DES"
    assert stents[1]["device_name"] is None and stents[1]["device_text"] == "Yukon Choice PC"

    unknown = {**body, "lesions": [{**lesion, "stents": [{**lesion["stents"][0], "stent_device_id": str(uuid.uuid4())}]}]}
    r = client.post(url, json=unknown, headers={**as_user("dra"), **idem()})
    assert r.status_code == 422 and r.json()["code"] == "STENT_UNKNOWN"

    db_admin.execute("UPDATE ref.stent_devices SET status = 'retired' WHERE platform_name = 'Orsiro'")
    try:
        assert "Orsiro" not in [d["platform_name"] for d in
                                client.get(f"{API}/stent-devices", headers=as_user("dra")).json()["items"]]
        assert "Orsiro" in [d["platform_name"] for d in client.get(
            f"{API}/stent-devices?include_retired=true", headers=as_user("dra")).json()["items"]]
        r = client.post(url, json=body, headers={**as_user("dra"), **idem()})
        assert r.status_code == 422 and r.json()["code"] == "STENT_RETIRED"
    finally:
        db_admin.execute("UPDATE ref.stent_devices SET status = 'active' WHERE platform_name = 'Orsiro'")
