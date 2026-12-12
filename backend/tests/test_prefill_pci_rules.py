"""Index PCI prefill rules on a stub chart (no database)."""
from datetime import date

import pytest

from app.prefill import NotAutomated, r_index_pci, r_index_pci_done, r_pci_summary

INDEX = date(2026, 11, 1)


class StubChart:
    def __init__(self, pcis, lesions, on=date(2026, 11, 5)):
        self.enrolment = {"index_date": INDEX}
        self.d = on
        self._pcis, self._lesions = pcis, lesions

    def index_pcis(self):
        return self._pcis

    def index_pci_lesions(self):
        return self._lesions


def lesion(vessel, treatment="stent", stents=(), timi=3, **kw):
    return {"vessel": vessel, "treatment": treatment, "final_timi_flow": timi, "is_cto": kw.get("cto", False),
            "is_bifurcation": kw.get("bif", False), "stents": list(stents)}


def stent(d, l, kind="DES"):
    return {"diameter_mm": d, "length_mm": l, "device_type": kind}


PRIMARY = {"procedure_id": "p1", "procedure_date": INDEX, "indication": "primary_pci_stemi", "urgency": "emergency",
           "access_site": "radial", "imaging_guidance": "none", "physiology": "none", "procedural_success": True,
           "complications": ["none", "no_reflow"]}


def run(rule, chart, code):
    return rule(chart, {"variable_code": code})


def test_index_pci_done_waits_for_the_window_to_close():
    assert run(r_index_pci_done, StubChart([], []), "index_pci_done") is None
    assert run(r_index_pci_done, StubChart([], [], on=date(2026, 12, 2)), "index_pci_done").value is False
    assert run(r_index_pci_done, StubChart([PRIMARY], []), "index_pci_done").value is True


def test_procedure_details_come_from_the_first_procedure():
    ch = StubChart([PRIMARY, {**PRIMARY, "procedure_id": "p2", "indication": "staged"}], [])
    found = run(r_index_pci, ch, "pci_indication")
    assert found.value == "primary_pci_stemi" and found.row_id == "p1"
    assert run(r_index_pci, ch, "pci_complications").value == ["no_reflow"]      # "none" dropped beside a real one
    assert run(r_index_pci, StubChart([{**PRIMARY, "access_site": None}], []), "pci_access_site") is None
    with pytest.raises(NotAutomated):
        run(r_index_pci, ch, "pci_contrast_ml")


def test_summary_counts_staged_lesions_and_skips_deferred_ones():
    lesions = [lesion("RCA", stents=[stent(3.5, 38), stent(3.0, 18)], cto=True),
               lesion("LAD", "deferred_by_physiology", timi=None),
               lesion("LAD", stents=[stent(2.75, 24, "DES")], bif=True),     # staged, same window
               lesion("OM", "DCB")]
    ch = StubChart([PRIMARY], lesions)
    get = lambda code: run(r_pci_summary, ch, code).value
    assert get("pci_vessels_treated") == ["LAD", "RCA", "OM"]
    assert get("pci_lesions_treated") == 3 and get("pci_stents_count") == 3
    assert get("pci_total_stent_length_mm") == 80 and get("pci_min_stent_diameter_mm") == 2.75
    assert get("pci_device_types") == ["DES", "DCB"]
    assert get("pci_cto_treated") is True and get("pci_bifurcation_treated") is True
    assert get("pci_final_timi3") is True


def test_summary_leaves_guesses_empty():
    typed = StubChart([PRIMARY], [lesion("LAD", stents=[stent(3.0, 20, None)])])
    assert run(r_pci_summary, typed, "pci_device_types") is None
    assert run(r_pci_summary, typed, "pci_stents_count").value == 1
    poor_flow = StubChart([PRIMARY], [lesion("LAD", timi=2, stents=[stent(3.0, 20)]), lesion("RCA", timi=None)])
    assert run(r_pci_summary, poor_flow, "pci_final_timi3").value is False
    unknown = StubChart([PRIMARY], [lesion("LAD", stents=[stent(3.0, 20)]), lesion("RCA", timi=None)])
    assert run(r_pci_summary, unknown, "pci_final_timi3") is None
    balloon = StubChart([PRIMARY], [lesion("LAD", "POBA")])
    assert run(r_pci_summary, balloon, "pci_stents_count").value == 0
    assert run(r_pci_summary, balloon, "pci_min_stent_diameter_mm") is None
    assert run(r_pci_summary, StubChart([], []), "pci_lesions_treated") is None
    only_deferred = StubChart([PRIMARY], [lesion("LAD", "deferred_by_physiology")])
    assert run(r_pci_summary, only_deferred, "pci_lesions_treated") is None
