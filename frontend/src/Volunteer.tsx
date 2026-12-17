import { useCallback, useEffect, useState } from "react";
import {
  ApiError, acceptStop, claimLoad, deliverStop, getLoads, getMyRuns, getNotices, holdLoad, pickupLoad, rejectStop, releaseLoad, returnLoad,
  type Load, type MyRuns, type Notice, type Profile, type Run, type Stop,
} from "./api";
import { changeText, followStop, latestChange, openOffers, routeState, secondsLeft, startQty, timeLeftText } from "./route";
import { Confirm, Field, Problem, Progress, SignOut, URGENCY_LABEL, problemText, useAction, useNow } from "./ui";

const STOP_WORDS: Record<Stop["status"], string> = {
  CONFIRMED: "Promised", PROPOSED: "Offered, waiting for your answer", DELIVERED: "Delivered", CANCELLED: "Cancelled",
};
const itemName = (item: string, size: string) => `${item}s, ${size}`;

/** The load ledger: one bar split into delivered, on the way, not assigned and returned, with numbers.
 *  Before pickup nothing is on the way yet: those items are only promised. (A label only; the server's numbers are the same.) */
export function LoadLedger({ load }: { load: Pick<Run, "delivered" | "assigned" | "unassigned" | "returned" | "status"> }) {
  return (
    <Progress parts={[
      { label: "Delivered", value: load.delivered, className: "done" },
      { label: load.status === "CLAIMED" ? "Promised" : "On the way", value: load.assigned, className: "moving" },
      { label: "Not assigned", value: load.unassigned, className: "open" },
      { label: "Returned", value: load.returned, className: "back" },
    ]} />
  );
}

function DeliverForm({ stop, onDone }: { stop: Stop; onDone: () => void }) {
  const [form, setForm] = useState(startQty(stop.qty));
  const current = followStop(form, stop.qty); // a new quantity shows at once; an unchanged one never overwrites typing
  if (current !== form) setForm(current);
  const { busy, problem, run } = useAction();
  return (
    <form onSubmit={(e) => { e.preventDefault(); run(() => deliverStop(stop.stop_id, Number(current.text))).finally(onDone); }}>
      <Field label={`How many did you hand over at ${stop.shelter_name}?`} type="number" value={current.text}
        onChange={(text) => setForm({ ...current, text })}
        hint={`Up to ${stop.qty}. If you hand over fewer, we look for another shelter for the rest.`} />
      <Problem text={problem} />
      <button className="primary" disabled={busy}>{busy ? "Please wait…" : "I delivered these"}</button>
    </form>
  );
}

/** One offered stop, with its own countdown and its own two buttons. */
function Offer({ stop, unit, onChanged }: { stop: Stop; unit: string; onChanged: () => void }) {
  const now = useNow();
  const { busy, problem, run } = useAction();
  return (
    <li>
      <strong>New stop: {stop.shelter_name}, {stop.area}</strong>
      <p>{stop.qty} {unit}</p>
      <p>Answer within {timeLeftText(secondsLeft(stop.expires_at, now))}. After that the offer goes away.</p>
      <Problem text={problem} />
      <button className="primary" disabled={busy} onClick={() => run(() => acceptStop(stop.stop_id)).finally(onChanged)}>{busy ? "Please wait…" : "Accept this stop"}</button>
      <Confirm label="I can't do this" question={`We will look for another shelter for these ${stop.qty} ${unit}. You will not be offered ${stop.shelter_name} again on this run.`}
        yes="Yes, I can't do this" keep="Keep the offer" busy={busy} onYes={() => run(() => rejectStop(stop.stop_id)).finally(onChanged)} />
    </li>
  );
}

/** No shelter wants some items: hold safely, take them back, or ask the admin. */
function NoShelter({ run, onChanged }: { run: Run; onChanged: () => void }) {
  const holdKey = `held:${run.load_id}`;
  const [held, setHeld] = useState(() => sessionStorage.getItem(holdKey) === "1");
  const hold = useAction();
  const back = useAction();
  const help = useAction();
  const unit = `${run.item}s`;
  return (
    <div>
      <Problem text={hold.problem || back.problem || help.problem} />
      {held && <p className="notice">You are holding {run.unassigned} {unit} safely. If a shelter asks for them, we will offer them to you.</p>}
      {run.help_requested && <p className="notice">The admin has been asked to help. Keep the items safe until they answer.</p>}
      {!held && <button className="primary" disabled={hold.busy}
        onClick={() => hold.run(() => holdLoad(run.load_id), () => { sessionStorage.setItem(holdKey, "1"); setHeld(true); onChanged(); })}>Hold them safely</button>}
      <Confirm label={`Take them back to ${run.point_name}`} question={`The keeper confirms when you arrive. You cannot undo this, and the ${run.unassigned} ${unit} will not be offered to any shelter meanwhile.`}
        yes="Yes, take them back" keep="Keep holding" busy={back.busy} onYes={() => back.run(() => returnLoad(run.load_id)).finally(onChanged)} />
      {!run.help_requested && <button disabled={help.busy} onClick={() => help.run(() => holdLoad(run.load_id, true)).finally(onChanged)}>Ask the admin for help</button>}
    </div>
  );
}

/** "Your route changed": what changed, the new stops, and what to do. It stays until the volunteer answers or the offer runs out. */
function RouteCard({ run, notices, onChanged }: { run: Run; notices: Notice[]; onChanged: () => void }) {
  const now = useNow();
  const state = routeState(run, now);
  if (state.kind === "none") return null;
  const change = changeText(latestChange(notices, run.load_id));
  const unit = `${run.item}s`;
  const title = state.kind === "return" ? "Take these items back"
    : (change || state.kind === "offers") ? "Your route changed" : "Some items have no shelter yet";
  return (
    <section className="route-card" aria-labelledby="route-title">
      <h2 id="route-title">{title}</h2>
      {change && <p><strong>{change}</strong></p>}
      {state.kind !== "return" && state.unassigned > 0 && <p>{state.unassigned} {unit} have no shelter yet.</p>}
      {state.kind === "offers" && (
        <ul className="offers">{openOffers(run, now).map((stop) => <Offer key={stop.stop_id} stop={stop} unit={unit} onChanged={onChanged} />)}</ul>
      )}
      {state.kind === "nothing" && <NoShelter run={run} onChanged={onChanged} />}
      {state.kind === "return" && <p>Take the {state.unassigned} {unit} back to {run.point_name}. The keeper confirms when you arrive.</p>}
    </section>
  );
}

function MyRun({ run, notices, onChanged }: { run: Run; notices: Notice[]; onChanged: () => void }) {
  const [sure, setSure] = useState(false);
  const { busy, problem, run: act } = useAction();
  const cannot = useAction();
  const stops = run.stops.filter((s) => s.status !== "CANCELLED");
  const next = run.status === "IN_TRANSIT" ? stops.find((s) => s.status === "CONFIRMED") : undefined;

  return (
    <>
      <h1>My run</h1>
      <RouteCard run={run} notices={notices} onChanged={onChanged} />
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
            {run.status === "IN_TRANSIT" && stop.status === "CONFIRMED" && (
              <>
                <Problem text={cannot.problem} />
                <Confirm label="I can't deliver here" question={`These ${stop.qty} ${run.item}s will not go to ${stop.shelter_name}. We will look for another shelter. You will not be offered ${stop.shelter_name} again on this run.`}
                  yes="Yes, I can't deliver here" keep="Keep this stop" busy={cannot.busy} onYes={() => cannot.run(() => rejectStop(stop.stop_id)).finally(onChanged)} />
              </>
            )}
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
  const [notices, setNotices] = useState<Notice[]>([]);
  const [problem, setProblem] = useState("");
  const [claiming, setClaiming] = useState("");
  const claim = useAction();

  const refresh = useCallback(async () => {
    try {
      const [mine, open, news] = await Promise.all([getMyRuns(), getLoads(), getNotices()]);
      setRuns(mine); setLoads(open.loads); setNotices(news.notices); setProblem("");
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
      {active && <MyRun run={active} notices={notices} onChanged={refresh} />}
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
