import { describe, expect, it } from "vitest";
import { rxDirections, rxName, rxVitals } from "@/lib/prescription";

describe("prescription lines", () => {
  it("names a tablet by form, generic name in capitals and strength", () => {
    expect(rxName({ generic_name: "Bisoprolol", dose_unit: "tablet", strength_label: "2.5 mg", brand_name_text: null }))
      .toBe("Tab. BISOPROLOL 2.5 mg");
    expect(rxName({ generic_name: "Aspirin", dose_unit: "mg", strength_label: "75 mg", brand_name_text: "Ecosprin" }))
      .toBe("ASPIRIN (Ecosprin)");
  });
  it("writes the directions in words with the duration", () => {
    expect(rxDirections({ dose_quantity: 1, dose_unit: "tablet", frequency_code: "OD", doses_per_day: null, route: "oral", duration_days: 30 }))
      .toBe("1 tablet once daily · for 30 days");
    expect(rxDirections({ dose_quantity: 2, dose_unit: "tablet", frequency_code: "BD", doses_per_day: null, route: "oral", duration_days: null }))
      .toBe("2 tablets twice daily · continue");
    expect(rxDirections({ dose_quantity: 1, dose_unit: "injection", frequency_code: "Q2W", doses_per_day: null, route: "sc", duration_days: null }))
      .toBe("1 injection every 2 weeks · sc · continue");
  });
  it("summarises the vitals", () => {
    expect(rxVitals({ systolic_bp: 128, diastolic_bp: 78, heart_rate: 64, weight_kg: 72.5, spo2: null }))
      .toBe("BP 128/78 mmHg · HR 64/min · Wt 72.5 kg");
    expect(rxVitals(null)).toBe("");
  });
});
