"use client";
import { useCallback, useEffect, useState } from "react";
import { Card, ErrorBanner, Field, Loading } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { can } from "@/lib/roles";
import { useSession } from "@/lib/session";
import { accessText, ASSIGNABLE_ROLES, centresText, STUDY_ROLE_LABELS } from "@/lib/studyTeam";
import type { StudyCandidate, StudyMember, StudyRole, StudySite, StudyTeam } from "@/lib/types";
import { useProtocols } from "@/lib/useProtocols";

const today = () => new Date().toLocaleDateString("en-CA");

function CentreChips({ sites, value, onChange }: { sites: StudySite[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <div className="chips" role="group" aria-label="Centres">
      {sites.map((s) => {
        const on = value.includes(s.centre_id);
        return (
          <button key={s.centre_id} type="button" className="chip" aria-pressed={on}
            onClick={() => onChange(on ? value.filter((x) => x !== s.centre_id) : [...value, s.centre_id])}>{s.centre_name}</button>
        );
      })}
    </div>
  );
}

function AddMember({ protocolId, sites, onDone, onCancel }: {
  protocolId: string; sites: StudySite[]; onDone: () => void; onCancel: () => void;
}) {
  const { api } = useSession();
  const [candidates, setCandidates] = useState<StudyCandidate[] | null>(null);
  const [userId, setUserId] = useState("");
  const [role, setRole] = useState<StudyRole | "">("");
  const [canExport, setCanExport] = useState(false);
  const [allCentres, setAllCentres] = useState(true);
  const [centres, setCentres] = useState<string[]>([]);
  const [validTo, setValidTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<{ items: StudyCandidate[] }>(`/protocols/${protocolId}/study-members/candidates`)
      .then((r) => setCandidates(r.data.items))
      .catch((e) => setError(e instanceof ApiError ? e.userMessage : "Could not load the people you can add"));
  }, [api, protocolId]);

  const ready = userId && role && (allCentres || centres.length > 0) && (!validTo || validTo >= today());
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/protocols/${protocolId}/study-members`, {
        method: "POST",
        body: { user_id: userId, study_role: role, can_export: canExport, centre_ids: allCentres ? null : centres, valid_to: validTo || null },
      });
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.userMessage : "Could not add the member");
      setBusy(false);
    }
  };

  return (
    <Card title="Add a member">
      <div className="stack">
        {error && <ErrorBanner message={error} />}
        {!candidates ? (!error && <Loading />) : (
          <>
            <div className="form-grid">
              <Field label="Person" htmlFor="st-user" hint="People with a role at a participating centre">
                <select id="st-user" className="input" value={userId} onChange={(e) => setUserId(e.target.value)}>
                  <option value="">Choose…</option>
                  {candidates.map((c) => <option key={c.user_id} value={c.user_id}>{c.full_name} ({c.centre_names.join(", ")})</option>)}
                </select>
              </Field>
              <Field label="Study role" htmlFor="st-role">
                <select id="st-role" className="input" value={role} onChange={(e) => setRole(e.target.value as StudyRole)}>
                  <option value="">Choose…</option>
                  {ASSIGNABLE_ROLES.map((r) => <option key={r} value={r}>{STUDY_ROLE_LABELS[r]}</option>)}
                </select>
              </Field>
              <Field label="Access ends" htmlFor="st-to" hint="Leave empty for no end date">
                <input id="st-to" type="date" className="input" min={today()} value={validTo} onChange={(e) => setValidTo(e.target.value)} />
              </Field>
            </div>
            <label className="check">
              <input type="checkbox" checked={canExport} onChange={(e) => setCanExport(e.target.checked)} />
              May request de-identified exports (each export still needs your approval)
            </label>
            <div className="field">
              <span className="label">Centres whose data they see</span>
              <div>
                <div className="segmented" role="group" aria-label="Centres whose data they see">
                  <button type="button" aria-pressed={allCentres} onClick={() => setAllCentres(true)}>All participating</button>
                  <button type="button" aria-pressed={!allCentres} onClick={() => setAllCentres(false)}>Chosen centres</button>
                </div>
              </div>
              {!allCentres && <div style={{ marginTop: 8 }}><CentreChips sites={sites} value={centres} onChange={setCentres} /></div>}
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn" onClick={onCancel}>Cancel</button>
              <button type="button" className="btn btn-primary" disabled={busy || !ready} onClick={() => void save()}>
                {busy ? "Adding…" : "Add member"}
              </button>
            </div>
          </>
        )}
      </div>
    </Card>
  );
}

type Change = { label: string; body: Record<string, unknown>; placeholder: string };

function MemberItem({ m, sites, manage, me, onChanged }: {
  m: StudyMember; sites: StudySite[]; manage: boolean; me: string | undefined; onChanged: () => void;
}) {
  const { api } = useSession();
  const [change, setChange] = useState<Change | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const editable = manage && m.status === "active" && m.study_role !== "chief_investigator" && m.user_id !== me;

  const save = async () => {
    if (!change) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/study-members/${m.membership_id}`, {
        method: "PATCH", ifMatch: `"${m.row_version}"`, changeReason: reason.trim(), body: change.body,
      });
      setChange(null);
      setReason("");
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.userMessage : "Could not change the membership");
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="med-item" data-status={m.in_force ? "active" : "stopped"}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="row" style={{ gap: 6 }}>
          <strong>{m.full_name ?? "Unknown user"}</strong>
          <span className="badge">{STUDY_ROLE_LABELS[m.study_role]}</span>
          {m.can_export && m.in_force && <span className="badge badge-info">exports</span>}
          {!m.in_force && <span className="badge badge-warn">{m.status === "revoked" ? "revoked" : "not in force"}</span>}
        </div>
        <div className="small">{centresText(m, sites)} · {accessText(m, today())}</div>
        <div className="small muted">
          Since {formatDate(m.valid_from)}{m.approved_by_name ? ` · approved by ${m.approved_by_name}` : ""}
        </div>
        {change && (
          <div className="row" style={{ marginTop: 8 }}>
            <input className="input" aria-label="Reason for the change" placeholder={change.placeholder}
              value={reason} onChange={(e) => setReason(e.target.value)} style={{ flex: 1, minWidth: 180 }} />
            <button type="button" className="btn btn-sm" onClick={() => setChange(null)}>Cancel</button>
            <button type="button" className="btn btn-sm btn-primary" disabled={busy || reason.trim().length < 3} onClick={() => void save()}>
              {change.label}
            </button>
          </div>
        )}
        {error && <ErrorBanner message={error} />}
      </div>
      {editable && !change && (
        <div className="row med-actions">
          {m.can_export
            ? <button type="button" className="btn btn-sm" onClick={() => setChange({ label: "Remove export rights", body: { can_export: false }, placeholder: "e.g. analysis finished" })}>Remove exports</button>
            : <button type="button" className="btn btn-sm" onClick={() => setChange({ label: "Give export rights", body: { can_export: true }, placeholder: "e.g. study statistician for the interim analysis" })}>Allow exports</button>}
          <button type="button" className="link-button small" onClick={() => setChange({ label: "Revoke access", body: { status: "revoked" }, placeholder: "e.g. left the study team" })}>revoke</button>
        </div>
      )}
    </li>
  );
}

export default function StudyTeamPage() {
  const { api, selection, me } = useSession();
  const { protocols, protocolId, setProtocolId, error: pError } = useProtocols();
  const [team, setTeam] = useState<StudyTeam | null>(null);
  const [showRevoked, setShowRevoked] = useState(false);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!protocolId) return;
    setError(null);
    try {
      setTeam((await api<StudyTeam>(`/protocols/${protocolId}/study-members`, { query: { include_revoked: showRevoked } })).data);
    } catch (e) {
      setError(e instanceof ApiError ? e.userMessage : "Could not load the study team");
    }
  }, [api, protocolId, showRevoked]);
  useEffect(() => { setTeam(null); setAdding(false); }, [protocolId]);
  useEffect(() => { void load(); }, [load]);

  if (!can(selection?.role, "study.team")) return <ErrorBanner message="Your role does not include study teams." />;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Study team</h1>
          <p>
            Who has study access to a registry across its centres, and who may request de-identified exports.
            {team && !team.can_manage && " You see your own access; the chief investigator manages the team."}
          </p>
        </div>
        {team?.can_manage && !adding && <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>Add member</button>}
      </div>
      {(error || pError) && <div style={{ marginBottom: 16 }}><ErrorBanner message={(error || pError)!} /></div>}
      <div className="row report-filters">
        <Field label="Registry protocol" htmlFor="st-protocol" className="report-protocol">
          <select id="st-protocol" className="input" value={protocolId} onChange={(e) => setProtocolId(e.target.value)}>
            {(protocols ?? []).map((p) => <option key={p.protocol_id} value={p.protocol_id}>{p.label}</option>)}
          </select>
        </Field>
        <label className="check" style={{ alignSelf: "flex-end" }}>
          <input type="checkbox" checked={showRevoked} onChange={(e) => setShowRevoked(e.target.checked)} /> Show revoked
        </label>
      </div>
      {!team ? (!error && <Loading />) : (
        <div className="stack">
          {adding && <AddMember protocolId={protocolId} sites={team.sites}
            onDone={() => { setAdding(false); void load(); }} onCancel={() => setAdding(false)} />}
          <Card title={<>Members <span className="badge">{team.items.length}</span></>} flush>
            {team.items.length === 0 ? <div className="empty">No study members you can see.</div> : (
              <ul className="plain">
                {team.items.map((m) => (
                  <MemberItem key={m.membership_id} m={m} sites={team.sites} manage={team.can_manage} me={me?.user_id} onChanged={() => void load()} />
                ))}
              </ul>
            )}
          </Card>
          {team.sites.length > 0 && (
            <p className="small muted">Participating centres: {team.sites.map((s) => s.centre_name).join(", ")}.</p>
          )}
        </div>
      )}
    </>
  );
}
