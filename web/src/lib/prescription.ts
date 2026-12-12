// The printed prescription: types from GET /encounters/{id}/prescription and how each line reads.
import { FREQUENCIES } from "./meds";

export interface RxMedicine {
  course_id: string;
  drug_code: string;
  generic_name: string;
  indication: string | null;
  started_on: string;
  event_type: string;
  effective_date: string;
  changed_here: boolean;
  brand_name_text: string | null;
  strength_label: string | null;
  dose_quantity: number | null;
  dose_unit: string | null;
  frequency_code: string | null;
  doses_per_day: number | null;
  route: string | null;
  duration_days: number | null;
  instructions: string | null;
  prescriber_source: string | null;
}

export interface Prescription {
  encounter_id: string;
  status: string;
  is_valid: boolean;
  date: string;
  signed_at: string | null;
  centre: { centre_name: string; address: string | null; contact_phone: string | null; contact_email: string | null;
    organisation_name: string } | null;
  prescriber: { full_name: string; qualifications: string | null; professional_reg_no: string | null } | null;
  patient: { local_patient_code: string; display_name: string; sex: string; age_years: number | null; mobile: string | null };
  diagnoses: { text: string | null; icd10_code: string | null; is_principal: boolean }[];
  vitals: { systolic_bp: number | null; diastolic_bp: number | null; heart_rate: number | null; weight_kg: number | null;
    spo2: number | null } | null;
  allergies: { allergen_text: string; reaction: string | null; severity: string | null }[];
  medicines: RxMedicine[];
  stopped: { generic_name: string; action: "held" | "stopped"; reason: string | null }[];
  advice: { lifestyle_advice: string | null; patient_education: string | null; referral_to: string | null };
  follow_up_date: string | null;
}

const FORM: Record<string, string> = { tablet: "Tab.", capsule: "Cap.", injection: "Inj.", puff: "Inh.", sachet: "Sachet" };

function num(n: number): string {
  return Number(n).toLocaleString("en-IN", { maximumFractionDigits: 3 });
}

/** "Tab. BISOPROLOL 2.5 mg": dosage form, generic name in capitals (as Indian prescribing rules ask), strength. */
export function rxName(m: Pick<RxMedicine, "generic_name" | "dose_unit" | "strength_label" | "brand_name_text">): string {
  const form = m.dose_unit ? FORM[m.dose_unit] : undefined;
  const strength = m.dose_unit === "mg" || m.dose_unit === "mcg" ? null : m.strength_label;
  const brand = m.brand_name_text ? ` (${m.brand_name_text})` : "";
  return [form, m.generic_name.toUpperCase(), strength].filter(Boolean).join(" ") + brand;
}

/** "1 tablet once daily · for 30 days" / "75 mg once daily · continue" */
export function rxDirections(m: Pick<RxMedicine, "dose_quantity" | "dose_unit" | "frequency_code" | "doses_per_day" | "route" | "duration_days">): string {
  const parts: string[] = [];
  if (m.dose_quantity !== null && m.dose_unit) {
    const qty = Number(m.dose_quantity);
    const unit = ["mg", "mcg", "ml"].includes(m.dose_unit) ? m.dose_unit : qty === 1 ? m.dose_unit : `${m.dose_unit}s`;
    const freq = FREQUENCIES.find(([c]) => c === m.frequency_code)?.[1].toLowerCase() ?? m.frequency_code ?? "";
    const extra = m.frequency_code === "other" && m.doses_per_day ? ` (${num(m.doses_per_day)} a day)` : "";
    parts.push(`${num(qty)} ${unit} ${m.frequency_code === "other" ? "" : freq}${extra}`.replace(/\s+/g, " ").trim());
  }
  if (m.route && m.route !== "oral") parts.push(m.route);
  parts.push(m.duration_days ? `for ${m.duration_days} day${m.duration_days === 1 ? "" : "s"}` : "continue");
  return parts.join(" · ");
}

export function rxVitals(v: Prescription["vitals"]): string {
  if (!v) return "";
  return [
    v.systolic_bp && v.diastolic_bp ? `BP ${v.systolic_bp}/${v.diastolic_bp} mmHg` : null,
    v.heart_rate ? `HR ${v.heart_rate}/min` : null,
    v.weight_kg ? `Wt ${num(v.weight_kg)} kg` : null,
    v.spo2 ? `SpO₂ ${v.spo2}%` : null,
  ].filter(Boolean).join(" · ");
}
