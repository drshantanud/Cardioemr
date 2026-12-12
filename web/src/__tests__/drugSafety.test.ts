import { describe, expect, it } from "vitest";
import { adherenceLine, adherenceTone, reactionLine, reactionsByDrug } from "@/lib/drugSafety";
import type { AdverseDrugReaction } from "@/lib/types";

const adr = (over: Partial<AdverseDrugReaction>): AdverseDrugReaction => ({
  adr_id: "a", patient_id: "p", course_id: null, drug_code: "RAMIPRIL", generic_name: "Ramipril", reaction_text: "dry cough",
  onset_date: "2026-12-01", severity: "mild", action_taken: "switched", causality: "probable", supporting_result_id: null,
  status: "active", resolved_on: null, created_at: "", recorded_by_name: null, row_version: 1, ...over,
});

describe("reaction and adherence wording", () => {
  it("describes a reaction with what was done and how likely the drug caused it", () => {
    expect(reactionLine(adr({}))).toBe("Ramipril: dry cough · mild · switched to another drug · probable cause");
    expect(reactionLine(adr({ action_taken: "none", causality: null, severity: "life_threatening" })))
      .toBe("Ramipril: dry cough · life-threatening");
  });
  it("describes adherence for all medicines or one", () => {
    expect(adherenceLine({ adherence: "partial", generic_name: null, method: "self_report", barriers: ["cost", "forgetfulness"] }))
      .toBe("Partial · all medicines · patient says · cost, forgets doses");
    expect(adherenceLine({ adherence: "poor", generic_name: "Atorvastatin", method: null, barriers: [] })).toBe("Poor · Atorvastatin");
    expect(adherenceTone("poor")).toBe("badge-danger");
  });
  it("groups only active reactions by drug", () => {
    const m = reactionsByDrug([adr({}), adr({ adr_id: "b", status: "resolved" }), adr({ adr_id: "c", drug_code: "ATORVASTATIN" })]);
    expect(m.get("RAMIPRIL")?.length).toBe(1);
    expect([...m.keys()].sort()).toEqual(["ATORVASTATIN", "RAMIPRIL"]);
  });
});
