import { formatDate } from "./format";
import type { StudyMember, StudyRole, StudySite } from "./types";

export const STUDY_ROLE_LABELS: Record<StudyRole, string> = {
  chief_investigator: "Chief investigator",
  co_investigator: "Co-investigator",
  statistician: "Statistician",
  data_manager: "Data manager",
  adjudicator: "Adjudicator",
  monitor: "Monitor",
};

/** Roles a chief investigator can give; the chief investigator role itself is set by a platform administrator. */
export const ASSIGNABLE_ROLES = (Object.keys(STUDY_ROLE_LABELS) as StudyRole[]).filter((r) => r !== "chief_investigator");

export function centresText(m: Pick<StudyMember, "centre_ids">, sites: StudySite[]): string {
  if (!m.centre_ids || m.centre_ids.length === 0) return "All participating centres";
  const names = m.centre_ids.map((id) => sites.find((s) => s.centre_id === id)?.centre_name ?? "another centre");
  return names.join(", ");
}

export function accessText(m: Pick<StudyMember, "status" | "valid_from" | "valid_to" | "in_force">, today: string): string {
  if (m.status === "revoked") return "Revoked";
  if (m.valid_from > today) return `Starts ${formatDate(m.valid_from)}`;
  if (!m.in_force) return `Ended ${formatDate(m.valid_to)}`;
  return m.valid_to ? `Until ${formatDate(m.valid_to)}` : "No end date";
}
