import { useCallback, useEffect, useState } from "react";
import { getOrgs, setOrgStatus, setUserStatus, type Org } from "./api";
import { Field, Problem, SignOut, problemText, useAction } from "./ui";

const TYPE_WORDS = { shelter: "Shelter", collection_point: "Collection point" };
const STATUS_WORDS = { PENDING: "Waiting for approval", APPROVED: "Approved", REJECTED: "Rejected", SUSPENDED: "Suspended" };

function OrgCard({ org, onChanged }: { org: Org; onChanged: () => void }) {
  const [how, setHow] = useState("");
  const { busy, problem, run } = useAction();
  const change = (status: string) => run(() => setOrgStatus(org.org_id, status, how.trim() || undefined), onChanged);
  return (
    <li>
      <h3>{org.name}</h3>
      <p>{TYPE_WORDS[org.type]} · {org.area} · <strong>{STATUS_WORDS[org.status]}</strong></p>
      {org.verified_how && <p>Checked: {org.verified_how}</p>}
      <Problem text={problem} />
      {org.status === "PENDING" && (
        <>
          <Field label="How did you check?" value={how} onChange={setHow} required={false} hint="For example: called the shelter." />
          <div className="row">
            <button className="primary" disabled={busy} onClick={() => change("APPROVED")}>Approve</button>
            <button disabled={busy} onClick={() => change("REJECTED")}>Reject</button>
          </div>
        </>
      )}
      {org.status === "APPROVED" && (
        <div className="row">
          <button disabled={busy} onClick={() => change("SUSPENDED")}>Suspend organisation</button>
          <button disabled={busy} onClick={() => run(() => setUserStatus(org.applicant_ref, "SUSPENDED"), onChanged)}>Suspend the person</button>
        </div>
      )}
      {org.status === "SUSPENDED" && (
        <div className="row">
          <button className="primary" disabled={busy} onClick={() => change("APPROVED")}>Reactivate organisation</button>
          <button disabled={busy} onClick={() => run(() => setUserStatus(org.applicant_ref, "ACTIVE"), onChanged)}>Reactivate the person</button>
        </div>
      )}
    </li>
  );
}

export default function Admin({ onSignedOut }: { onSignedOut: () => void }) {
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  const [problem, setProblem] = useState("");
  const refresh = useCallback(async () => {
    try { setOrgs((await getOrgs()).orgs); setProblem(""); } catch (error) { setProblem(problemText(error)); }
  }, []);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 5000); return () => clearInterval(timer); }, [refresh]);
  const waiting = orgs?.filter((o) => o.status === "PENDING") ?? [];
  const others = orgs?.filter((o) => o.status !== "PENDING") ?? [];

  return (
    <main>
      <h1>Approvals</h1>
      <Problem text={problem} />
      <h2>Waiting for you ({waiting.length})</h2>
      {orgs && waiting.length === 0 && <p>Nobody is waiting. This page updates by itself.</p>}
      <ul className="cards">{waiting.map((o) => <OrgCard key={o.org_id} org={o} onChanged={refresh} />)}</ul>
      <h2>All other organisations</h2>
      <ul className="cards">{others.map((o) => <OrgCard key={o.org_id} org={o} onChanged={refresh} />)}</ul>
      <SignOut onSignedOut={onSignedOut} />
    </main>
  );
}
