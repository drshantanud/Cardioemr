import type { AdherenceAssessment, AdherenceLevel, AdrAction, AdrCausality, AdrSeverity, AdverseDrugReaction } from "./types";

export const ADR_SEVERITY: [AdrSeverity, string][] = [
  ["mild", "Mild"], ["moderate", "Moderate"], ["severe", "Severe"], ["life_threatening", "Life-threatening"],
];
export const ADR_ACTION: [AdrAction, string][] = [
  ["none", "None, continued"], ["dose_reduced", "Dose reduced"], ["held", "Held"], ["discontinued", "Stopped"],
  ["switched", "Switched to another drug"],
];
export const ADR_CAUSALITY: [AdrCausality, string][] = [
  ["certain", "Certain"], ["probable", "Probable"], ["possible", "Possible"], ["unlikely", "Unlikely"],
  ["unassessable", "Cannot assess"],
];
export const ADHERENCE_LEVEL: [AdherenceLevel, string][] = [
  ["good", "Good"], ["partial", "Partial"], ["poor", "Poor"], ["unknown", "Unknown"],
];
export const ADHERENCE_METHOD: [string, string][] = [
  ["self_report", "Patient says"], ["pill_count", "Pill count"], ["refill_record", "Pharmacy refills"],
  ["questionnaire", "Questionnaire"], ["caregiver", "Caregiver says"],
];
export const ADHERENCE_BARRIER: [string, string][] = [
  ["cost", "Cost"], ["side_effects", "Side effects"], ["forgetfulness", "Forgets doses"], ["pill_burden", "Too many pills"],
  ["availability", "Not available"], ["belief", "Doubts the need"], ["other", "Other"],
];

const label = (list: [string, string][], code: string | null | undefined) =>
  list.find(([c]) => c === code)?.[1] ?? (code ? code.replace(/_/g, " ") : "");

export const severityLabel = (s: string) => label(ADR_SEVERITY, s);
export const actionLabel = (s: string) => label(ADR_ACTION, s);
export const causalityLabel = (s: string | null) => label(ADR_CAUSALITY, s);
export const adherenceLabel = (s: string) => label(ADHERENCE_LEVEL, s);
export const methodLabel = (s: string | null) => label(ADHERENCE_METHOD, s);
export const barrierLabel = (s: string) => label(ADHERENCE_BARRIER, s);

/** "Ramipril: dry cough · mild · switched to another drug · probable" */
export function reactionLine(r: Pick<AdverseDrugReaction, "generic_name" | "reaction_text" | "severity" | "action_taken" | "causality">): string {
  const parts = [severityLabel(r.severity).toLowerCase()];
  if (r.action_taken !== "none") parts.push(actionLabel(r.action_taken).toLowerCase());
  if (r.causality) parts.push(`${causalityLabel(r.causality).toLowerCase()} cause`);
  return `${r.generic_name}: ${r.reaction_text} · ${parts.join(" · ")}`;
}

/** "Partial · all medicines · patient says · cost, forgets doses" */
export function adherenceLine(a: Pick<AdherenceAssessment, "adherence" | "generic_name" | "method" | "barriers">): string {
  const parts = [adherenceLabel(a.adherence), a.generic_name ?? "all medicines"];
  if (a.method) parts.push(methodLabel(a.method).toLowerCase());
  if (a.barriers.length) parts.push(a.barriers.map((b) => barrierLabel(b).toLowerCase()).join(", "));
  return parts.join(" · ");
}

export function adherenceTone(level: AdherenceLevel): string {
  return level === "good" ? "badge-ok" : level === "partial" ? "badge-warn" : level === "poor" ? "badge-danger" : "";
}

/** Active reactions to a drug, for a warning beside a medicine. */
export function reactionsByDrug(items: AdverseDrugReaction[]): Map<string, AdverseDrugReaction[]> {
  const m = new Map<string, AdverseDrugReaction[]>();
  for (const r of items) if (r.status === "active") m.set(r.drug_code, [...(m.get(r.drug_code) ?? []), r]);
  return m;
}
