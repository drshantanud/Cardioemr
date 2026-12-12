import { describe, expect, it } from "vitest";
import { accessText, ASSIGNABLE_ROLES, centresText } from "@/lib/studyTeam";

const sites = [
  { centre_id: "c1", centre_name: "Pune Main", centre_code: "PUN" },
  { centre_id: "c2", centre_name: "Nashik", centre_code: "NSK" },
];

describe("study team", () => {
  it("never offers the chief investigator role", () => {
    expect(ASSIGNABLE_ROLES).not.toContain("chief_investigator");
    expect(ASSIGNABLE_ROLES).toContain("data_manager");
  });
  it("names the centres of a membership", () => {
    expect(centresText({ centre_ids: null }, sites)).toBe("All participating centres");
    expect(centresText({ centre_ids: ["c2", "c1"] }, sites)).toBe("Nashik, Pune Main");
    expect(centresText({ centre_ids: ["x"] }, sites)).toBe("another centre");
  });
  it("describes when access applies", () => {
    const base = { status: "active" as const, valid_from: "2026-01-01", valid_to: null, in_force: true };
    expect(accessText(base, "2026-12-12")).toBe("No end date");
    expect(accessText({ ...base, status: "revoked", in_force: false }, "2026-12-12")).toBe("Revoked");
    expect(accessText({ ...base, valid_from: "2027-01-01", in_force: false }, "2026-12-12")).toMatch(/^Starts /);
    expect(accessText({ ...base, valid_to: "2026-06-30", in_force: false }, "2026-12-12")).toMatch(/^Ended /);
    expect(accessText({ ...base, valid_to: "2027-06-30" }, "2026-12-12")).toMatch(/^Until /);
  });
});
