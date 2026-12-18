import { useCallback, useEffect, useState } from "react";
import { getAudit, getDashboard, getOrgs, reassignLoad, setOrgStatus, setUserStatus, type AuditEntry, type Dashboard, type LedgerLoad, type Org } from "./api";
import { Choice, Field, Placeholder, Problem, SignOut, problemText, useAction } from "./ui";
import { LoadLedger } from "./Volunteer";
import { loadHouse } from "./town";
import { Go, Scene } from "./Scene";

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
            <Go disabled={busy} onClick={() => change("APPROVED")}>Approve</Go>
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
          <Go disabled={busy} onClick={() => change("APPROVED")}>Reactivate organisation</Go>
          <button disabled={busy} onClick={() => run(() => setUserStatus(org.applicant_ref, "ACTIVE"), onChanged)}>Reactivate the person</button>
        </div>
      )}
    </li>
  );
}

const sizeText = (size: string) => (size === "any" ? "any size" : size);

function Totals({ totals }: { totals: Dashboard["totals"] }) {
  return (
    <dl className="totals">
      <div><dt>Delivered</dt><dd>{totals.delivered}</dd></div>
      <div><dt>On the road</dt><dd>{totals.on_the_road}</dd></div>
      <div><dt>Still needed</dt><dd>{totals.still_needed}</dd></div>
    </dl>
  );
}

/** Only unassigned items can be sent on. The volunteer still has to accept, so the admin never moves a load to someone else. */
function ReassignForm({ load, requests, onDone }: { load: LedgerLoad; requests: Dashboard["open_requests"]; onDone: () => void }) {
  const choices = requests.filter((r) => r.item === load.item);
  const [requestId, setRequestId] = useState(choices[0]?.request_id ?? "");
  const [qty, setQty] = useState(String(Math.min(load.unassigned, choices[0]?.open ?? load.unassigned)));
  const { busy, problem, run } = useAction();
  if (load.unassigned === 0 || load.return_requested) return <p>Nothing here can be sent on: {load.return_requested ? "the volunteer is taking the items back." : "every item has a shelter."}</p>;
  if (choices.length === 0) return <p>No shelter is asking for {load.item}s right now.</p>;
  return (
    <form onSubmit={(e) => { e.preventDefault(); run(() => reassignLoad(load.load_id, requestId, Number(qty)), onDone); }}>
      <Choice label="Offer the items to" value={requestId} onChange={setRequestId}
        options={choices.map((r): [string, string] => [r.request_id, `${r.shelter}: ${r.open} open`])} />
      <Field label="How many?" type="number" value={qty} onChange={setQty} hint={`Up to ${load.unassigned}. The volunteer has 15 minutes to accept.`} />
      <Problem text={problem} />
      <Go disabled={busy}>{busy ? "Please wait…" : "Send the offer"}</Go>
    </form>
  );
}

const loadName = (l: LedgerLoad) => `${l.size} ${l.item}s, ${sizeText(l.size_label)}`;

function History({ entries }: { entries: AuditEntry[] }) {
  if (entries.length === 0) return <p>Nothing has happened yet.</p>;
  return (
    <ol className="history">
      {entries.map((e, i) => (
        <li key={`${e.at}-${i}`}>
          <strong>{e.action.charAt(0) + e.action.slice(1).toLowerCase().replaceAll("_", " ")}</strong>
          <small>{e.at.slice(0, 16).replace("T", " ")} UTC · {e.entity} {e.entity_id} · by {e.actor_ref}</small>
        </li>
      ))}
    </ol>
  );
}

export default function Admin({ onSignedOut }: { onSignedOut: () => void }) {
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  const [board, setBoard] = useState<Dashboard | null>(null);
  const [history, setHistory] = useState<AuditEntry[] | null>(null);
  const [problem, setProblem] = useState("");
  const refresh = useCallback(async () => {
    try {
      const [o, b, h] = await Promise.all([getOrgs(), getDashboard(), getAudit(10)]);
      setOrgs(o.orgs); setBoard(b); setHistory(h.entries); setProblem("");
    } catch (error) { setProblem(problemText(error)); }
  }, []);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 5000); return () => clearInterval(timer); }, [refresh]);
  const waiting = orgs?.filter((o) => o.status === "PENDING") ?? [];
  const others = orgs?.filter((o) => o.status !== "PENDING") ?? [];

  // The one scene: everything delivered so far in the sky, and the first load on the road as a house. Lists stay plain.
  const road = board?.loads_on_the_road[0];
  return (
    <main className="wide">
      {board && (
        <Scene label="Admin" houses={road ? [loadHouse(road.load_id, loadName(road), road)] : []} unit={road ? `${road.item}s` : undefined}
          sky={{ big: board.totals.delivered, words: "delivered" }} />
      )}
      <h1>Admin</h1>
      <Problem text={problem} />
      {!board && !problem && <Placeholder cards={1} />}
      {board && <Totals totals={board.totals} />}
      <div className="columns">
      <div>
      <h2>Loads on the road ({board?.loads_on_the_road.length ?? 0})</h2>
      {board && board.loads_on_the_road.length === 0 && <p>No load is on the road right now.</p>}
      <ul className="cards">
        {board?.loads_on_the_road.map((l) => (
          <li key={l.load_id}><h3>{loadName(l)}</h3><LoadLedger load={{ ...l, status: "IN_TRANSIT" }} /></li>
        ))}
      </ul>
      <h2>Loads needing help ({board?.loads_needing_help.length ?? 0})</h2>
      {board && board.loads_needing_help.length === 0 && <p>No volunteer has asked for help.</p>}
      <ul className="cards">
        {board?.loads_needing_help.map((l) => (
          <li key={l.load_id}>
            <h3>{loadName(l)}</h3>
            <LoadLedger load={{ ...l, status: "IN_TRANSIT" }} />
            <ReassignForm load={l} requests={board.open_requests} onDone={refresh} />
          </li>
        ))}
      </ul>
      </div>
      <div>
      <h2>Approvals: waiting for you ({waiting.length})</h2>
      {orgs && waiting.length === 0 && <p>Nobody is waiting. This page updates by itself.</p>}
      <ul className="cards">{waiting.map((o) => <OrgCard key={o.org_id} org={o} onChanged={refresh} />)}</ul>
      <h2>All other organisations</h2>
      <ul className="cards">{others.map((o) => <OrgCard key={o.org_id} org={o} onChanged={refresh} />)}</ul>
      <h2>Recent history</h2>
      {history && <History entries={history} />}
      </div>
      </div>
      <SignOut onSignedOut={onSignedOut} />
    </main>
  );
}
