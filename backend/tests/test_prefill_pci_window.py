"""Index PCI prefill against the database: which procedures fall in the 30-day window.

Uses the charted CAD patient 3 in fixtures.sql (index date 200 days ago, baseline 2 days later).
Everything is written inside one transaction that is rolled back, so other tests see no change."""
from datetime import timedelta

import pytest
from psycopg.rows import dict_row

from app.prefill import Chart, derive
from conftest import CAD_BASELINE3, CENTRE_A, PATIENT3

USER = "00000000-0000-0000-0000-0000000000d1"


class AdminCtx:
    """The two read helpers Chart needs, on the admin connection (window logic only; RLS is tested elsewhere)."""
    def __init__(self, conn):
        self.conn, self.centre_id = conn, CENTRE_A

    def one(self, query, params=None):
        with self.conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(query, params).fetchone()

    def all(self, query, params=None):
        with self.conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(query, params).fetchall()


def add_pci(ctx, day, status="final", indication="staged", lesions=(), **proc):
    """A procedure `day` days after the index date with lesions [(vessel, treatment, timi, [(dia, len), ...])]."""
    p = ctx.one("""INSERT INTO clinical.pci_procedures (patient_id, centre_id, procedure_date, indication, status,
                                                         urgency, access_site, procedural_success, complications)
                   SELECT %s, %s, index_date + %s, %s, %s, %s, %s, %s, %s FROM registry.enrolments
                    WHERE enrolment_id = (SELECT enrolment_id FROM registry.assessments WHERE assessment_id = %s)
                   RETURNING procedure_id""",
                (PATIENT3, CENTRE_A, day, indication, status, proc.get("urgency"), proc.get("access_site"),
                 proc.get("success"), proc.get("complications"), CAD_BASELINE3))["procedure_id"]
    xience = ctx.one("SELECT stent_device_id FROM ref.stent_devices WHERE platform_name = 'XIENCE Skypoint'")
    for n, (vessel, treatment, timi, stents) in enumerate(lesions, 1):
        lid = ctx.one("""INSERT INTO clinical.pci_lesions (procedure_id, patient_id, centre_id, lesion_number, vessel,
                                                           treatment, final_timi_flow)
                         VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING lesion_id""",
                      (p, PATIENT3, CENTRE_A, n, vessel, treatment, timi))["lesion_id"]
        for s, (dia, length) in enumerate(stents, 1):
            ctx.one("""INSERT INTO clinical.pci_stents (lesion_id, patient_id, centre_id, sequence_number,
                                                        stent_device_id, diameter_mm, length_mm)
                       VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING stent_id""",
                    (lid, PATIENT3, CENTRE_A, s, xience["stent_device_id"], dia, length))
    return p


@pytest.fixture
def ctx(db_admin):
    with db_admin.transaction(force_rollback=True):
        db_admin.execute("SELECT set_config('app.centre_id', %s, true), set_config('app.user_id', %s, true)",
                         (CENTRE_A, USER))
        yield AdminCtx(db_admin)


def chart(ctx, days_after_index=2):
    a = ctx.one("SELECT * FROM registry.assessments WHERE assessment_id = %s", (CAD_BASELINE3,))
    idx = ctx.one("SELECT index_date FROM registry.enrolments WHERE enrolment_id = %s", (a["enrolment_id"],))
    return Chart(ctx, {**a, "assessment_date": idx["index_date"] + timedelta(days=days_after_index)})


def answers(ch, codes):
    defs = {d["variable_code"]: d for d in ch.ctx.all("""
        SELECT d.variable_code, d.derivation_key FROM registry.variable_definitions d
          JOIN registry.registry_types t USING (registry_type_id)
         WHERE t.registry_code = 'CAD' AND d.variable_code = ANY(%s)""", (list(codes),))}
    out = {}
    for c in codes:
        f = derive(ch, defs[c])
        out[c] = None if f is None else (f.value, f.row_id)
    return out


def test_window_takes_final_procedures_from_index_to_day_30(ctx):
    add_pci(ctx, -1, indication="chronic_coronary_syndrome", lesions=[("RCA", "stent", 3, [(4.0, 38)])])  # before index
    first = add_pci(ctx, 0, indication="nstemi", urgency="urgent", access_site="radial", success=True,
                    complications=["none"],
                    lesions=[("LAD", "stent", 3, [(3.0, 28)]), ("RCA", "deferred_by_physiology", None, [])])
    add_pci(ctx, 2, status="draft", lesions=[("OM", "stent", 3, [(2.25, 12)])])
    add_pci(ctx, 3, status="entered_in_error", lesions=[("DIAGONAL", "stent", 3, [(2.5, 15)])])
    add_pci(ctx, 30, lesions=[("LCX", "stent", 3, [(2.5, 15)])])                    # staged, last day of the window
    add_pci(ctx, 31, lesions=[("RAMUS", "stent", 3, [(2.25, 8)])])                  # one day too late
    got = answers(chart(ctx), ["index_pci_done", "pci_indication", "pci_urgency", "pci_success", "pci_complications",
                               "pci_vessels_treated", "pci_lesions_treated", "pci_stents_count",
                               "pci_total_stent_length_mm", "pci_min_stent_diameter_mm", "pci_device_types",
                               "pci_final_timi3"])
    assert got["index_pci_done"] == (True, first)
    assert got["pci_indication"] == ("nstemi", first) and got["pci_urgency"] == ("urgent", first)
    assert got["pci_success"] == (True, first) and got["pci_complications"] == (["none"], first)
    assert got["pci_vessels_treated"][0] == ["LAD", "LCX"]
    assert got["pci_lesions_treated"][0] == 2 and got["pci_stents_count"][0] == 2
    assert got["pci_total_stent_length_mm"][0] == 43 and got["pci_min_stent_diameter_mm"][0] == 2.5
    assert got["pci_device_types"][0] == ["DES"] and got["pci_final_timi3"][0] is True


def test_no_pci_is_answered_only_after_the_window(ctx):
    add_pci(ctx, 31, lesions=[("LAD", "stent", 3, [(3.0, 20)])])
    assert answers(chart(ctx, 30), ["index_pci_done"])["index_pci_done"] is None
    assert answers(chart(ctx, 31), ["index_pci_done"])["index_pci_done"] == (False, None)
    assert answers(chart(ctx, 31), ["pci_lesions_treated"])["pci_lesions_treated"] is None
