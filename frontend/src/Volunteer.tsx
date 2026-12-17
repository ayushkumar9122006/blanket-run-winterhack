import { useCallback, useEffect, useState } from "react";
import {
  ApiError, acceptStop, claimLoad, deliverStop, getLoads, getMyRuns, getNotices, holdLoad, pickupLoad, rejectStop, releaseLoad, returnLoad,
  type Load, type MyRuns, type Notice, type Profile, type Run, type Stop,
} from "./api";
import { changeText, followStop, latestChange, openOffers, routeState, secondsLeft, startQty, timeLeftText } from "./route";
import { Confirm, Field, Problem, Progress, SignOut, problemText, useAction, useNow } from "./ui";
import { itemName as itemWord, sizeName, stopStatus, t, timeLeftWords, urgencyName } from "./text";

const itemName = (item: string, size: string) => `${itemWord(item)}, ${sizeName(size)}`;
const changeWords = {
  cancelled: (shelter: string) => t("vol.change.cancelled", { shelter }),
  reduced: (shelter: string, now: number, was: number) => t("vol.change.reduced", { shelter, now, was }),
};

/** The load ledger: one bar split into delivered, on the way, not assigned and returned, with numbers.
 *  Before pickup nothing is on the way yet: those items are only promised. (A label only; the server's numbers are the same.) */
export function LoadLedger({ load }: { load: Pick<Run, "delivered" | "assigned" | "unassigned" | "returned" | "status"> }) {
  return (
    <Progress parts={[
      { label: t("ledger.delivered"), value: load.delivered, className: "done" },
      { label: load.status === "CLAIMED" ? t("ledger.promised") : t("ledger.onTheWay"), value: load.assigned, className: "moving" },
      { label: t("ledger.notAssigned"), value: load.unassigned, className: "open" },
      { label: t("ledger.returned"), value: load.returned, className: "back" },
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
      <Field label={t("vol.deliverQuestion", { shelter: stop.shelter_name })} type="number" value={current.text}
        onChange={(text) => setForm({ ...current, text })}
        hint={t("vol.deliverHint", { qty: stop.qty })} />
      <Problem text={problem} />
      <button className="primary" disabled={busy}>{busy ? t("app.wait") : t("vol.delivered")}</button>
    </form>
  );
}

/** One offered stop, with its own countdown and its own two buttons. */
function Offer({ stop, unit, onChanged }: { stop: Stop; unit: string; onChanged: () => void }) {
  const now = useNow();
  const { busy, problem, run } = useAction();
  return (
    <li>
      <strong>{t("vol.newStop", { shelter: stop.shelter_name, area: stop.area })}</strong>
      <p>{stop.qty} {unit}</p>
      <p>{t("vol.answerWithin", { time: timeLeftText(secondsLeft(stop.expires_at, now), { min: t("time.min"), s: t("time.s") }) })}</p>
      <Problem text={problem} />
      <button className="primary" disabled={busy} onClick={() => run(() => acceptStop(stop.stop_id)).finally(onChanged)}>{busy ? t("app.wait") : t("vol.accept")}</button>
      <Confirm label={t("vol.cant")} question={t("vol.cantQuestion", { qty: stop.qty, unit, shelter: stop.shelter_name })}
        yes={t("vol.cantYes")} keep={t("vol.keepOffer")} busy={busy} onYes={() => run(() => rejectStop(stop.stop_id)).finally(onChanged)} />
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
  const unit = itemWord(run.item);
  return (
    <div>
      <Problem text={hold.problem || back.problem || help.problem} />
      {held && <p className="notice">{t("vol.holding", { qty: run.unassigned, unit })}</p>}
      {run.help_requested && <p className="notice">{t("vol.adminAsked")}</p>}
      {!held && <button className="primary" disabled={hold.busy}
        onClick={() => hold.run(() => holdLoad(run.load_id), () => { sessionStorage.setItem(holdKey, "1"); setHeld(true); onChanged(); })}>{t("vol.hold")}</button>}
      <Confirm label={t("vol.takeBack", { point: run.point_name })} question={t("vol.takeBackQuestion", { qty: run.unassigned, unit })}
        yes={t("vol.takeBackYes")} keep={t("vol.keepHolding")} busy={back.busy} onYes={() => back.run(() => returnLoad(run.load_id)).finally(onChanged)} />
      {!run.help_requested && <button disabled={help.busy} onClick={() => help.run(() => holdLoad(run.load_id, true)).finally(onChanged)}>{t("vol.askAdmin")}</button>}
    </div>
  );
}

/** "Your route changed": what changed, the new stops, and what to do. It stays until the volunteer answers or the offer runs out. */
function RouteCard({ run, notices, onChanged }: { run: Run; notices: Notice[]; onChanged: () => void }) {
  const now = useNow();
  const state = routeState(run, now);
  if (state.kind === "none") return null;
  const change = changeText(latestChange(notices, run.load_id), changeWords);
  const unit = itemWord(run.item);
  const title = state.kind === "return" ? t("vol.routeTitle.return")
    : (change || state.kind === "offers") ? t("vol.routeTitle.changed") : t("vol.routeTitle.nothing");
  return (
    <section className="route-card" aria-labelledby="route-title">
      <h2 id="route-title">{title}</h2>
      {change && <p><strong>{change}</strong></p>}
      {state.kind !== "return" && state.unassigned > 0 && <p>{t("vol.noShelterYet", { qty: state.unassigned, unit })}</p>}
      {state.kind === "offers" && (
        <ul className="offers">{openOffers(run, now).map((stop) => <Offer key={stop.stop_id} stop={stop} unit={unit} onChanged={onChanged} />)}</ul>
      )}
      {state.kind === "nothing" && <NoShelter run={run} onChanged={onChanged} />}
      {state.kind === "return" && <p>{t("vol.takeBackText", { qty: state.unassigned, unit, point: run.point_name })}</p>}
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
      <h1>{t("vol.myRun")}</h1>
      <RouteCard run={run} notices={notices} onChanged={onChanged} />
      <section className="cards">
        <h2>{run.size} {itemName(run.item, run.size_label)}</h2>
        <p>{run.status === "CLAIMED" ? t("vol.pickUpAt", { point: run.point_name }) : t("vol.haveWithYou")}</p>
        <LoadLedger load={run} />
      </section>
      <h2>{t("vol.stopsInOrder")}</h2>
      <ol className="stops">
        {stops.map((stop, i) => (
          <li key={stop.stop_id} className={stop === next ? "next" : undefined}>
            <strong>{i + 1}. {stop.shelter_name}</strong>, {stop.area}
            <p>{stop.status === "DELIVERED" ? t("vol.handed", { done: stop.delivered_qty, qty: stop.qty }) : stop.qty} · {stopStatus(stop.status)}</p>
            {stop === next && <DeliverForm stop={stop} onDone={onChanged} />}
            {run.status === "IN_TRANSIT" && stop.status === "CONFIRMED" && (
              <>
                <Problem text={cannot.problem} />
                <Confirm label={t("vol.cantDeliver")} question={t("vol.cantDeliverQuestion", { qty: stop.qty, unit: itemWord(run.item), shelter: stop.shelter_name })}
                  yes={t("vol.cantDeliverYes")} keep={t("vol.keepStop")} busy={cannot.busy} onYes={() => cannot.run(() => rejectStop(stop.stop_id)).finally(onChanged)} />
              </>
            )}
          </li>
        ))}
      </ol>
      {stops.length === 0 && <p>{t("vol.noStops")}</p>}
      <Problem text={problem} />
      {run.status === "CLAIMED" && (
        <>
          <button className="primary" disabled={busy} onClick={() => act(() => pickupLoad(run.load_id)).finally(onChanged)}>{busy ? t("app.wait") : t("vol.pickedUp")}</button>
          {!sure && <button onClick={() => setSure(true)}>{t("vol.release")}</button>}
          {sure && (
            <div className="row">
              <p>{t("vol.releaseText")}</p>
              <button className="danger" disabled={busy} onClick={() => act(() => releaseLoad(run.load_id)).finally(() => { setSure(false); onChanged(); })}>{t("vol.releaseYes")}</button>
              <button className="link" onClick={() => setSure(false)}>{t("vol.keepLoad")}</button>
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
      <p>{t("vol.pickUp", { point: load.point_name })}</p>
      <p>{t("vol.deliverTo", { shelter: load.shelter_name, km: load.distance_km })}</p>
      <p><strong>{urgencyName(load.needed_by)}</strong></p>
      <button className="primary" disabled={busy} onClick={onClaim}>{busy ? t("app.wait") : t("vol.claim", { qty: load.match_qty })}</button>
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
      {org?.status === "PENDING" && <p className="notice">{t("vol.pending", { org: org.name })}</p>}
      {org?.status === "REJECTED" && <p className="notice">{t("vol.rejected", { org: org.name })}</p>}
      <Problem text={problem} />
      {active && <MyRun run={active} notices={notices} onChanged={refresh} />}
      {!active && (
        <>
          <h1>{t("vol.loadsNear")}</h1>
          <Problem text={taken ? t("vol.justTaken") : claim.problem} />
          {loads && loads.length === 0 && <p>{t("vol.noLoads")}</p>}
          <ul className="cards">
            {loads?.map((load) => <LoadCard key={load.load_id} load={load} busy={claim.busy && claiming === load.load_id} onClaim={() => tryClaim(load)} />)}
          </ul>
          {runs && runs.past.length > 0 && (
            <>
              <h2>{t("vol.earlier")}</h2>
              <ul className="cards">
                {runs.past.map((past) => <li key={past.load_id}><p>{t("vol.pastDelivered", { qty: past.delivered, name: itemName(past.item, past.size_label) })}</p></li>)}
              </ul>
            </>
          )}
        </>
      )}
      {!org && !active && <button className="link" onClick={onApply}>{t("auth.weAreOrg")}</button>}
      <SignOut onSignedOut={onSignedOut} />
    </main>
  );
}
