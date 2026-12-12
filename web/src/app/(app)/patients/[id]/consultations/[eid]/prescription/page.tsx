"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ErrorBanner, Loading } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { rxDirections, rxName, rxVitals, type Prescription } from "@/lib/prescription";
import { useSession } from "@/lib/session";

/** A prescription to print from one consultation. Only a signed consultation prints without the DRAFT mark. */
export default function PrescriptionPage() {
  const { id, eid } = useParams<{ id: string; eid: string }>();
  const { api } = useSession();
  const [rx, setRx] = useState<Prescription | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Prescription>(`/encounters/${eid}/prescription`).then((r) => setRx(r.data))
      .catch((e) => setError(e instanceof ApiError ? e.userMessage : "Could not load the prescription"));
  }, [api, eid]);

  if (error) return <ErrorBanner message={error} />;
  if (!rx) return <Loading />;
  const p = rx.patient;
  const advice = [rx.advice.lifestyle_advice, rx.advice.patient_education].filter(Boolean) as string[];

  return (
    <>
      <div className="row no-print rx-toolbar">
        <Link href={`/patients/${id}/consultations/${eid}`} className="btn">Back to the consultation</Link>
        <span className="small muted" style={{ flex: 1 }}>
          {rx.is_valid ? "Signed consultation." : "This consultation is a draft: the prescription prints marked DRAFT until it is signed."}
        </span>
        <button type="button" className="btn btn-primary" onClick={() => window.print()}>Print</button>
      </div>
      <article className="rx-page" data-draft={!rx.is_valid || undefined} aria-label="Prescription">
        {!rx.is_valid && <div className="rx-watermark" aria-hidden>DRAFT</div>}
        <header className="rx-head">
          <div>
            <div className="rx-centre">{rx.centre?.centre_name}</div>
            {rx.centre?.organisation_name && rx.centre.organisation_name !== rx.centre.centre_name && (
              <div className="small">{rx.centre.organisation_name}</div>
            )}
            {rx.centre?.address && <div className="small">{rx.centre.address}</div>}
            <div className="small">{[rx.centre?.contact_phone, rx.centre?.contact_email].filter(Boolean).join(" · ")}</div>
          </div>
          <div className="rx-doctor">
            <div className="rx-doctor-name">{rx.prescriber?.full_name}</div>
            {rx.prescriber?.qualifications && <div className="small">{rx.prescriber.qualifications}</div>}
            {rx.prescriber?.professional_reg_no && <div className="small">Reg. no. {rx.prescriber.professional_reg_no}</div>}
          </div>
        </header>

        <section className="rx-patient">
          <div><strong>{p.display_name}</strong> · {p.age_years != null ? `${p.age_years} y` : "age not known"} · {p.sex}</div>
          <div>ID {p.local_patient_code}{p.mobile ? ` · ${p.mobile}` : ""}</div>
          <div>Date {formatDate(rx.date)}</div>
        </section>

        {(rx.diagnoses.length > 0 || rxVitals(rx.vitals)) && (
          <section className="rx-block">
            {rx.diagnoses.length > 0 && (
              <div><span className="rx-label">Diagnosis</span> {rx.diagnoses.map((d) => d.text).filter(Boolean).join("; ")}</div>
            )}
            {rxVitals(rx.vitals) && <div><span className="rx-label">Vitals</span> {rxVitals(rx.vitals)}</div>}
          </section>
        )}
        <section className="rx-block">
          <span className="rx-label">Allergies</span>{" "}
          {rx.allergies.length ? rx.allergies.map((a) => a.allergen_text + (a.reaction ? ` (${a.reaction})` : "")).join("; ") : "none known"}
        </section>

        <section className="rx-block">
          <div className="rx-symbol" aria-label="Prescription">℞</div>
          {rx.medicines.length === 0 ? <p className="muted">No medicines.</p> : (
            <ol className="rx-meds">
              {rx.medicines.map((m) => (
                <li key={m.course_id}>
                  <div className="rx-med-name">{rxName(m)}{m.changed_here && m.event_type === "initiate" ? <span className="rx-new"> new</span> : null}
                    {m.changed_here && m.event_type !== "initiate" && m.event_type !== "reconcile_continue" ? <span className="rx-new"> dose changed</span> : null}</div>
                  <div>{rxDirections(m)}{m.instructions ? ` · ${m.instructions}` : ""}</div>
                </li>
              ))}
            </ol>
          )}
          {rx.stopped.length > 0 && (
            <div className="rx-stop">
              <span className="rx-label">Stop taking</span>{" "}
              {rx.stopped.map((s) => `${s.generic_name.toUpperCase()}${s.action === "held" ? " (for now)" : ""}`).join(", ")}
            </div>
          )}
        </section>

        {(advice.length > 0 || rx.advice.referral_to) && (
          <section className="rx-block">
            <span className="rx-label">Advice</span>
            {advice.map((a, i) => <p key={i} className="rx-advice">{a}</p>)}
            {rx.advice.referral_to && <p className="rx-advice">Referred to: {rx.advice.referral_to}</p>}
          </section>
        )}
        {rx.follow_up_date && (
          <section className="rx-block"><span className="rx-label">Review on</span> {formatDate(rx.follow_up_date)}</section>
        )}

        <footer className="rx-foot">
          <div className="small muted">
            {rx.is_valid && rx.signed_at ? `Signed electronically ${formatDateTime(rx.signed_at)}` : "Not signed"}
          </div>
          <div className="rx-sign">
            <div className="rx-sign-line" />
            <div>{rx.prescriber?.full_name}</div>
          </div>
        </footer>
      </article>
    </>
  );
}
