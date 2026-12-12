"use client";
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/api";
import {
  ADHERENCE_BARRIER, ADHERENCE_LEVEL, ADHERENCE_METHOD, ADR_ACTION, ADR_CAUSALITY, ADR_SEVERITY, adherenceLabel,
  adherenceLine, adherenceTone, reactionLine, severityLabel,
} from "@/lib/drugSafety";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { AdherenceAssessment, AdverseDrugReaction, Drug, MedicationCourse } from "@/lib/types";
import { ErrorBanner, Field, Loading } from "./ui";

const today = () => new Date().toLocaleDateString("en-CA");

function DrugPicker({ onPick }: { onPick: (d: Drug) => void }) {
  const { api } = useSession();
  const [q, setQ] = useState("");
  const [items, setItems] = useState<Drug[]>([]);
  useEffect(() => {
    if (q.trim().length < 2) {
      setItems([]);
      return;
    }
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      api<{ items: Drug[] }>("/drugs", { query: { q: q.trim(), limit: 6 }, signal: ctrl.signal })
        .then((r) => setItems(r.data.items)).catch(() => undefined);
    }, 200);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [q, api]);
  return (
    <div className="typeahead">
      <input id="adr-drug-search" className="input" value={q} onChange={(e) => setQ(e.target.value)}
        placeholder="Generic or brand name" autoComplete="off" aria-label="Search for the drug" />
      {items.length > 0 && (
        <ul className="typeahead-list" role="listbox" aria-label="Matching drugs">
          {items.map((d) => (
            <li key={d.drug_code}>
              <button type="button" role="option" aria-selected={false} onClick={() => onPick(d)}>
                <strong>{d.generic_name}</strong>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ReactionForm({ patientId, courses, onSaved, onCancel }: {
  patientId: string; courses: MedicationCourse[]; onSaved: () => void; onCancel: () => void;
}) {
  const { api } = useSession();
  const [course, setCourse] = useState(courses[0]?.course_id ?? "other");
  const [drug, setDrug] = useState<Drug | null>(null);
  const [reaction, setReaction] = useState("");
  const [onset, setOnset] = useState(today());
  const [severity, setSeverity] = useState("");
  const [action, setAction] = useState("");
  const [causality, setCausality] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const picked = courses.find((c) => c.course_id === course);
  const ready = (picked || drug) && reaction.trim().length >= 2 && onset && severity && action;

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/patients/${patientId}/adverse-drug-reactions`, {
        method: "POST",
        body: {
          course_id: picked?.course_id, drug_code: picked ? undefined : drug?.drug_code, reaction_text: reaction.trim(),
          onset_date: onset, severity, action_taken: action, causality: causality || undefined,
        },
      });
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError ? e.userMessage : "Could not save the reaction");
      setBusy(false);
    }
  };

  return (
    <div className="subpanel stack" style={{ gap: 12 }}>
      <h3>Record adverse drug reaction</h3>
      {error && <ErrorBanner message={error} />}
      <div className="form-grid">
        <Field label="Medicine" htmlFor="adr-course" required className="span-3">
          <select id="adr-course" className="input" value={course} onChange={(e) => { setCourse(e.target.value); setDrug(null); }}>
            {courses.map((c) => (
              <option key={c.course_id} value={c.course_id}>{c.generic_name}{c.status === "stopped" ? " (stopped)" : ""}</option>
            ))}
            <option value="other">Another drug…</option>
          </select>
        </Field>
        {course === "other" && (
          <Field label="Drug" htmlFor="adr-drug-search" required className="span-3">
            {drug ? (
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>{drug.generic_name}</strong>
                <button type="button" className="link-button small" onClick={() => setDrug(null)}>change</button>
              </div>
            ) : <DrugPicker onPick={setDrug} />}
          </Field>
        )}
        <Field label="Reaction" htmlFor="adr-reaction" required className="span-4">
          <input id="adr-reaction" className="input" value={reaction} onChange={(e) => setReaction(e.target.value)}
            placeholder="e.g. dry cough, myalgia, hyperkalaemia (K 6.1)" />
        </Field>
        <Field label="Started on" htmlFor="adr-onset" required className="span-2">
          <input id="adr-onset" type="date" className="input" value={onset} max={today()} onChange={(e) => setOnset(e.target.value)} />
        </Field>
        <Field label="Severity" htmlFor="adr-severity" required className="span-2">
          <select id="adr-severity" className="input" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">—</option>
            {ADR_SEVERITY.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
          </select>
        </Field>
        <Field label="What was done" htmlFor="adr-action" required className="span-2">
          <select id="adr-action" className="input" value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">—</option>
            {ADR_ACTION.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
          </select>
        </Field>
        <Field label="Caused by the drug" htmlFor="adr-causality" className="span-2">
          <select id="adr-causality" className="input" value={causality} onChange={(e) => setCausality(e.target.value)}>
            <option value="">—</option>
            {ADR_CAUSALITY.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
          </select>
        </Field>
      </div>
      {action && action !== "none" && picked && picked.status !== "stopped" && (
        <div className="small muted">This records the reaction only. Change {picked.generic_name} itself in the medicines list.</div>
      )}
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button type="button" className="btn btn-primary" disabled={busy || !ready} onClick={() => void save()}>
          {busy ? "Saving…" : "Record reaction"}
        </button>
      </div>
    </div>
  );
}

function AdherenceForm({ patientId, encounterId, courses, onSaved, onCancel }: {
  patientId: string; encounterId?: string; courses: MedicationCourse[]; onSaved: () => void; onCancel: () => void;
}) {
  const { api } = useSession();
  const [course, setCourse] = useState("");
  const [level, setLevel] = useState("");
  const [method, setMethod] = useState("self_report");
  const [barriers, setBarriers] = useState<string[]>([]);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/patients/${patientId}/adherence`, {
        method: "POST",
        body: { course_id: course || undefined, encounter_id: encounterId, adherence: level, method: method || undefined,
          barriers, notes: notes.trim() || undefined },
      });
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError ? e.userMessage : "Could not save adherence");
      setBusy(false);
    }
  };
  const toggle = (b: string) => setBarriers(barriers.includes(b) ? barriers.filter((x) => x !== b) : [...barriers, b]);

  return (
    <div className="subpanel stack" style={{ gap: 12 }}>
      <h3>Record adherence</h3>
      {error && <ErrorBanner message={error} />}
      <div className="form-grid">
        <Field label="For" htmlFor="adh-course" className="span-3">
          <select id="adh-course" className="input" value={course} onChange={(e) => setCourse(e.target.value)}>
            <option value="">All medicines</option>
            {courses.filter((c) => c.status !== "stopped").map((c) => <option key={c.course_id} value={c.course_id}>{c.generic_name}</option>)}
          </select>
        </Field>
        <Field label="How it was assessed" htmlFor="adh-method" className="span-3">
          <select id="adh-method" className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
            {ADHERENCE_METHOD.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
          </select>
        </Field>
      </div>
      <div className="field">
        <span className="label" id="adh-level-label">Adherence<span className="req" aria-hidden>*</span></span>
        <div><div className="segmented" role="group" aria-labelledby="adh-level-label">
          {ADHERENCE_LEVEL.map(([c, l]) => (
            <button key={c} type="button"  aria-pressed={level === c}
              onClick={() => setLevel(c)}>{l}</button>
          ))}
        </div></div>
      </div>
      {(level === "partial" || level === "poor") && (
        <div className="field">
          <span className="label" id="adh-barriers-label">Why doses are missed</span>
          <div className="chips" role="group" aria-labelledby="adh-barriers-label">
            {ADHERENCE_BARRIER.map(([c, l]) => (
              <button key={c} type="button" className="chip" aria-pressed={barriers.includes(c)}
                onClick={() => toggle(c)}>{l}</button>
            ))}
          </div>
        </div>
      )}
      <Field label="Notes" htmlFor="adh-notes">
        <input id="adh-notes" className="input" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. misses evening doses" />
      </Field>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button type="button" className="btn btn-primary" disabled={busy || !level} onClick={() => void save()}>
          {busy ? "Saving…" : "Record adherence"}
        </button>
      </div>
    </div>
  );
}

function ReactionItem({ r, canWrite, onChanged }: { r: AdverseDrugReaction; canWrite: boolean; onChanged: () => void }) {
  const { api } = useSession();
  const [mode, setMode] = useState<"resolved" | "entered_in_error" | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/adverse-drug-reactions/${r.adr_id}`, {
        method: "PATCH", ifMatch: `"${r.row_version}"`, changeReason: reason.trim(), body: { status: mode },
      });
      setMode(null);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.userMessage : "Could not update the reaction");
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="med-item" data-status={r.status === "resolved" ? "stopped" : r.status}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="row" style={{ gap: 6 }}>
          <strong>{r.generic_name}</strong>
          <span className={`badge ${r.severity === "mild" ? "badge-warn" : "badge-danger"}`}>{r.severity.replace(/_/g, " ")}</span>
          {r.status === "resolved" && <span className="badge">resolved {formatDate(r.resolved_on)}</span>}
        </div>
        <div className="small">{reactionLine(r).replace(`${r.generic_name}: `, "").replace(` · ${severityLabel(r.severity).toLowerCase()}`, "")}</div>
        <div className="small muted">Since {formatDate(r.onset_date)}{r.recorded_by_name ? ` · recorded by ${r.recorded_by_name}` : ""}</div>
        {mode && (
          <div className="row" style={{ marginTop: 8 }}>
            <input className="input" aria-label="Reason for the change" placeholder={mode === "resolved" ? "e.g. cough settled off ramipril" : "Why it is wrong"}
              value={reason} onChange={(e) => setReason(e.target.value)} style={{ flex: 1, minWidth: 180 }} />
            <button type="button" className="btn btn-sm" onClick={() => setMode(null)}>Cancel</button>
            <button type="button" className="btn btn-sm btn-primary" disabled={busy || reason.trim().length < 3} onClick={() => void save()}>
              {mode === "resolved" ? "Mark resolved" : "Mark entered in error"}
            </button>
          </div>
        )}
        {error && <ErrorBanner message={error} />}
      </div>
      {canWrite && !mode && (
        <div className="row med-actions">
          {r.status === "active" && <button type="button" className="btn btn-sm" onClick={() => setMode("resolved")}>Resolved</button>}
          <button type="button" className="link-button small" onClick={() => setMode("entered_in_error")}>entered in error</button>
        </div>
      )}
    </li>
  );
}

/** Adverse drug reactions and adherence, beside the medicines list. */
export function DrugSafetyPanel({ patientId, encounterId, can: allowed, refreshKey, onChanged }: {
  patientId: string; encounterId?: string; can: { adr: boolean; adherence: boolean };
  refreshKey?: number; onChanged?: () => void;
}) {
  const { api } = useSession();
  const [reactions, setReactions] = useState<AdverseDrugReaction[] | null>(null);
  const [adherence, setAdherence] = useState<AdherenceAssessment[]>([]);
  const [courses, setCourses] = useState<MedicationCourse[]>([]);
  const [open, setOpen] = useState<"adr" | "adherence" | null>(null);
  const [showResolved, setShowResolved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [r, a, m] = await Promise.all([
        api<{ items: AdverseDrugReaction[] }>(`/patients/${patientId}/adverse-drug-reactions`),
        api<{ items: AdherenceAssessment[] }>(`/patients/${patientId}/adherence`, { query: { limit: 10 } }),
        api<{ items: MedicationCourse[] }>(`/patients/${patientId}/medications`, { query: { include_stopped: true } }),
      ]);
      setReactions(r.data.items);
      setAdherence(a.data.items);
      setCourses(m.data.items.filter((c) => c.status !== "entered_in_error"));
    } catch (e) {
      setError(e instanceof ApiError ? e.userMessage : "Could not load reactions and adherence");
    }
  }, [api, patientId]);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const done = () => {
    setOpen(null);
    void load();
    onChanged?.();
  };
  if (!reactions) return error ? <ErrorBanner message={error} /> : <Loading />;
  const active = reactions.filter((r) => r.status === "active");
  const resolved = reactions.filter((r) => r.status === "resolved");
  const latestOverall = adherence.find((a) => a.course_id === null);
  const perMedicine = adherence.filter((a) => a.course_id !== null && (!latestOverall || a.assessed_on >= latestOverall.assessed_on));

  return (
    <div className="stack" style={{ gap: 14 }}>
      {error && <ErrorBanner message={error} />}
      <div>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 className="subhead">Adverse drug reactions</h3>
          {allowed.adr && open !== "adr" && (
            <button type="button" className="btn btn-sm" onClick={() => setOpen("adr")}>Record reaction</button>
          )}
        </div>
        {active.length === 0 && <div className="muted small">No active reactions recorded.</div>}
        <ul className="plain med-list">
          {[...active, ...(showResolved ? resolved : [])].map((r) => (
            <ReactionItem key={r.adr_id} r={r} canWrite={allowed.adr} onChanged={done} />
          ))}
        </ul>
        {resolved.length > 0 && (
          <button type="button" className="link-button small" onClick={() => setShowResolved((s) => !s)}>
            {showResolved ? "Hide resolved" : `Show ${resolved.length} resolved`}
          </button>
        )}
        {open === "adr" && <ReactionForm patientId={patientId} courses={courses} onSaved={done} onCancel={() => setOpen(null)} />}
      </div>
      <div>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 className="subhead">Adherence</h3>
          {allowed.adherence && open !== "adherence" && (
            <button type="button" className="btn btn-sm" onClick={() => setOpen("adherence")}>Record adherence</button>
          )}
        </div>
        {adherence.length === 0 ? <div className="muted small">Not assessed yet.</div> : (
          <ul className="plain adherence-list">
            {[...(latestOverall ? [latestOverall] : []), ...perMedicine].slice(0, 5).map((a) => (
              <li key={a.adherence_id} style={{ display: "block" }}>
                <span className={`badge ${adherenceTone(a.adherence)}`}>{adherenceLabel(a.adherence)}</span>{" "}
                <span className="small">{adherenceLine(a).split(" · ").slice(1).join(" · ")}</span>
                <span className="small muted"> · {formatDate(a.assessed_on)}{a.notes ? ` · ${a.notes}` : ""}</span>
              </li>
            ))}
          </ul>
        )}
        {open === "adherence" && (
          <AdherenceForm patientId={patientId} encounterId={encounterId} courses={courses} onSaved={done} onCancel={() => setOpen(null)} />
        )}
      </div>
    </div>
  );
}
