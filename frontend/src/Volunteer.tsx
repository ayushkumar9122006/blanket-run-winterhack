import { useCallback, useEffect, useState } from "react";
import { ApiError, claimLoad, deliverStop, getLoads, getMyRuns, pickupLoad, releaseLoad, type Load, type MyRuns, type Profile, type Run, type Stop } from "./api";
import { Field, Problem, Progress, SignOut, URGENCY_LABEL, problemText, useAction } from "./ui";

const STOP_WORDS: Record<Stop["status"], string> = {
  CONFIRMED: "Promised", PROPOSED: "Offered, waiting for your answer", DELIVERED: "Delivered", CANCELLED: "Cancelled",
};
const itemName = (item: string, size: string) => `${item}s, ${size}`;

/** The load ledger: one bar split into delivered, on the way, not assigned and returned, with numbers. */
export function LoadLedger({ load }: { load: Pick<Run, "delivered" | "assigned" | "unassigned" | "returned"> }) {
  return (
    <Progress parts={[
      { label: "Delivered", value: load.delivered, className: "done" },
      { label: "On the way", value: load.assigned, className: "moving" },
      { label: "Not assigned", value: load.unassigned, className: "open" },
      { label: "Returned", value: load.returned, className: "back" },
    ]} />
  );
}

function DeliverForm({ stop, onDone }: { stop: Stop; onDone: () => void }) {
  const [qty, setQty] = useState(String(stop.qty));
  const { busy, problem, run } = useAction();
  return (
    <form onSubmit={(e) => { e.preventDefault(); run(() => deliverStop(stop.stop_id, Number(qty))).finally(onDone); }}>
      <Field label={`How many did you hand over at ${stop.shelter_name}?`} type="number" value={qty} onChange={setQty}
        hint={`Up to ${stop.qty}. If you hand over fewer, we look for another shelter for the rest.`} />
      <Problem text={problem} />
      <button className="primary" disabled={busy}>{busy ? "Please wait…" : "I delivered these"}</button>
    </form>
  );
}

function MyRun({ run, onChanged }: { run: Run; onChanged: () => void }) {
  const [sure, setSure] = useState(false);
  const { busy, problem, run: act } = useAction();
  const stops = run.stops.filter((s) => s.status !== "CANCELLED");
  const next = run.status === "IN_TRANSIT" ? stops.find((s) => s.status === "CONFIRMED") : undefined;

  return (
    <>
      <h1>My run</h1>
      <section className="cards">
        <h2>{run.size} {itemName(run.item, run.size_label)}</h2>
        <p>{run.status === "CLAIMED" ? `Pick it up at ${run.point_name}.` : "You have these with you."}</p>
        <LoadLedger load={run} />
      </section>
      <h2>Stops, in order</h2>
      <ol className="stops">
        {stops.map((stop, i) => (
          <li key={stop.stop_id} className={stop === next ? "next" : undefined}>
            <strong>{i + 1}. {stop.shelter_name}</strong>, {stop.area}
            <p>{stop.status === "DELIVERED" ? `${stop.delivered_qty} of ${stop.qty}` : stop.qty} · {STOP_WORDS[stop.status]}</p>
            {stop === next && <DeliverForm stop={stop} onDone={onChanged} />}
          </li>
        ))}
      </ol>
      {stops.length === 0 && <p>No stops are left on this run yet.</p>}
      <Problem text={problem} />
      {run.status === "CLAIMED" && (
        <>
          <button className="primary" disabled={busy} onClick={() => act(() => pickupLoad(run.load_id)).finally(onChanged)}>{busy ? "Please wait…" : "I picked it up"}</button>
          {!sure && <button onClick={() => setSure(true)}>Release this load</button>}
          {sure && (
            <div className="row">
              <p>The load goes back on the shelf for another volunteer. You can only do this before you pick it up.</p>
              <button className="danger" disabled={busy} onClick={() => act(() => releaseLoad(run.load_id)).finally(() => { setSure(false); onChanged(); })}>Yes, release it</button>
              <button className="link" onClick={() => setSure(false)}>Keep this load</button>
            </div>
          )}
        </>
      )}
    </>
  );
}

function LoadCard({ load, busy, onClaim }: { load: Load; busy: boolean; onClaim: () => void }) {
  return (
    <li>
      <h2>{load.match_qty} {itemName(load.item, load.size_label)}</h2>
      <p>Pick up at {load.point_name}</p>
      <p>Deliver to {load.shelter_name}, {load.distance_km} km away</p>
      <p><strong>{URGENCY_LABEL[load.needed_by]}</strong></p>
      <button className="primary" disabled={busy} onClick={onClaim}>{busy ? "Please wait…" : `Claim these ${load.match_qty}`}</button>
    </li>
  );
}

export default function Volunteer({ profile, onApply, onSignedOut }: { profile: Profile; onApply: () => void; onSignedOut: () => void }) {
  const [loads, setLoads] = useState<Load[] | null>(null);
  const [runs, setRuns] = useState<MyRuns | null>(null);
  const [problem, setProblem] = useState("");
  const [claiming, setClaiming] = useState("");
  const claim = useAction();

  const refresh = useCallback(async () => {
    try {
      const [mine, open] = await Promise.all([getMyRuns(), getLoads()]);
      setRuns(mine); setLoads(open.loads); setProblem("");
    } catch (error) { setProblem(problemText(error)); }
  }, []);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 5000); return () => clearInterval(timer); }, [refresh]); // PLAN.md: every 5 seconds, no WebSockets

  async function tryClaim(load: Load) {
    setClaiming(load.load_id);
    await claim.run(() => claimLoad(load.load_id), refresh).catch(() => undefined);
    setClaiming("");
  }

  // The claim lost the race: say so in plain words and show the fresh list at once.
  const taken = claim.error instanceof ApiError && claim.error.code === "ALREADY_CLAIMED";
  useEffect(() => { if (claim.error) refresh(); }, [claim.error, refresh]);

  const org = profile.org;
  const active = runs?.active ?? null;
  return (
    <main>
      {org?.status === "PENDING" && <p className="notice">Your application for {org.name} is waiting for an admin. You can carry loads as a volunteer in the meantime.</p>}
      {org?.status === "REJECTED" && <p className="notice">Your application for {org.name} was not approved. Contact the admin if this is a mistake.</p>}
      <Problem text={problem} />
      {active && <MyRun run={active} onChanged={refresh} />}
      {!active && (
        <>
          <h1>Loads near a need</h1>
          <Problem text={taken ? "This load was just taken. We refreshed the list. Pick another one." : claim.problem} />
          {loads && loads.length === 0 && <p>No loads are waiting for a shelter right now. This page updates by itself.</p>}
          <ul className="cards">
            {loads?.map((load) => <LoadCard key={load.load_id} load={load} busy={claim.busy && claiming === load.load_id} onClaim={() => tryClaim(load)} />)}
          </ul>
          {runs && runs.past.length > 0 && (
            <>
              <h2>Earlier runs</h2>
              <ul className="cards">
                {runs.past.map((past) => <li key={past.load_id}><p>{past.delivered} {itemName(past.item, past.size_label)} delivered</p></li>)}
              </ul>
            </>
          )}
        </>
      )}
      {!org && !active && <button className="link" onClick={onApply}>We are a shelter or collection point</button>}
      <SignOut onSignedOut={onSignedOut} />
    </main>
  );
}
