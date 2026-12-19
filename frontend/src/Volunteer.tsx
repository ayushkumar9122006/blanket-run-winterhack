import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, acceptStop, claimLoad, deliverStop, getLoads, getMyRuns, getNotices, holdLoad, pickupLoad, rejectStop, releaseLoad, returnLoad,
  type Load, type MyRuns, type Notice, type Profile, type Run, type Stop,
} from "./api";
import {
  changeText, followStop, latestChange, openOffers, rememberDelivery, routeState, runSummary, secondsLeft, startQty, summaryText, timeLeftText,
  type FinishedRun, type RunSummary,
} from "./route";
import { deliverAllOf, loadHouse, ridePosition, runHouses, totalsByKind, type HouseIn } from "./town";
import { Go, Key, Scene } from "./Scene";
import { Confirm, DeleteAccount, Field, Placeholder, Problem, SignOut, problemText, useAction, useNow } from "./ui";
import { useBackStep } from "./useBack";
import { itemName as itemWord, sizeName, stopStatus, t, timeLeftWords, urgencyName } from "./text";
import { backgroundRefresh } from "./refresh";

const itemName = (item: string, size: string) => `${itemWord(item)}, ${sizeName(size)}`;
const changeWords = {
  cancelled: (shelter: string) => t("vol.change.cancelled", { shelter }),
  reduced: (shelter: string, now: number, was: number) => t("vol.change.reduced", { shelter, now, was }),
};

/** The load ledger as a plain text key: delivered, on the way, not assigned and returned, with numbers. Used in
 *  plain rows (keeper and admin lists); the one scene at the top of a page draws the same numbers as windows. */
export function LoadLedger({ load }: { load: Pick<Run, "delivered" | "assigned" | "unassigned" | "returned" | "status"> }) {
  return <Key parts={totalsByKind([loadHouse("load", "", load)])} claimed={load.status === "CLAIMED"} />;
}

function DeliverForm({ stop, onDelivered, onDone, onBack }: { stop: Stop; onDelivered: (run: Run) => void; onDone: () => void; onBack: () => void }) {
  const [form, setForm] = useState(startQty(stop.qty));
  const current = followStop(form, stop.qty); // a new quantity shows at once; an unchanged one never overwrites typing
  if (current !== form) setForm(current);
  const { busy, problem, run } = useAction();
  return (
    <form onSubmit={(e) => { e.preventDefault(); run(async () => onDelivered(await deliverStop(stop.stop_id, Number(current.text)))).finally(onDone); }}>
      <Field label={t("vol.deliverQuestion", { shelter: stop.shelter_name })} type="number" value={current.text}
        onChange={(text) => setForm({ ...current, text })}
        hint={t("vol.deliverHint", { qty: stop.qty })} />
      <Problem text={problem} />
      <Go disabled={busy}>{busy ? t("app.wait") : t("vol.delivered")}</Go>
      <button type="button" className="link" onClick={onBack}>{t("apply.back")}</button>
    </form>
  );
}

/** "I delivered 8 here" is one tap. The number on the button is the number sent (never read again in between), and a
 *  double tap sends it once. If the stop changed meanwhile the server refuses, the error says so, and the refresh
 *  puts the new number on the button. "Different number" opens the quantity box for a part delivery. */
function DeliverStop({ stop, onDelivered, onChanged }: { stop: Stop; onDelivered: (run: Run) => void; onChanged: () => void }) {
  const [other, setOther] = useState(false);
  useBackStep(`deliver:${stop.stop_id}`, other, () => setOther(false)); // Back closes the quantity form
  const { busy, problem, run } = useAction();
  const { stopId, qty } = deliverAllOf(stop);
  if (other) return <DeliverForm stop={stop} onDelivered={onDelivered} onDone={onChanged} onBack={() => setOther(false)} />;
  return (
    <>
      <Problem text={problem} />
      <Go disabled={busy} onClick={() => run(async () => onDelivered(await deliverStop(stopId, qty))).finally(onChanged)}>
        {busy ? t("app.wait") : t("vol.deliverHere", { qty })}
      </Go>
      <button className="link small" onClick={() => setOther(true)}>{t("vol.otherNumber")}</button>
    </>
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
      <Go tone="berry" disabled={busy} onClick={() => run(() => acceptStop(stop.stop_id)).finally(onChanged)}>{busy ? t("app.wait") : t("vol.accept")}</Go>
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
      {!held && <Go disabled={hold.busy}
        onClick={() => hold.run(() => holdLoad(run.load_id), () => { sessionStorage.setItem(holdKey, "1"); setHeld(true); onChanged(); })}>{t("vol.hold")}</Go>}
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
  // Slide in only when the card appears while the volunteer is looking, never when the page opens with it already there.
  const shownAtStart = useRef<boolean | null>(null);
  if (shownAtStart.current === null || state.kind === "none") shownAtStart.current = state.kind !== "none";
  if (state.kind === "none") return null;
  const notice = latestChange(notices, run.load_id);
  const change = changeText(notice, changeWords);
  const cut = notice && !notice.data.cancelled && notice.data.old_qty > notice.data.new_qty ? notice.data : null;
  const unit = itemWord(run.item);
  const title = state.kind === "return" ? t("vol.routeTitle.return")
    : (change || state.kind === "offers") ? t("vol.routeTitle.changed") : t("vol.routeTitle.nothing");
  return (
    <section className={`route-card${shownAtStart.current ? "" : " slide-in"}`} aria-labelledby="route-title">
      <h2 id="route-title">{title}</h2>
      {cut && <div className="cut" aria-hidden="true"><s>{cut.old_qty}</s><span>{cut.new_qty}</span></div>}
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

function MyRun({ run, notices, onChanged, onDelivered }: { run: Run; notices: Notice[]; onChanged: () => void; onDelivered: (run: Run) => void }) {
  const [sure, setSure] = useState(false);
  useBackStep("release", sure, () => setSure(false));
  const { busy, problem, run: act } = useAction();
  const cannot = useAction();
  const stops = run.stops.filter((s) => s.status !== "CANCELLED");
  const next = run.status === "IN_TRANSIT" ? stops.find((s) => s.status === "CONFIRMED") : undefined;
  const claimed = run.status === "CLAIMED";

  const withMe = run.assigned + run.unassigned;
  const ahead = stops.filter((s) => s.status !== "DELIVERED").length;
  return (
    <>
      <Scene houses={runHouses(run)} claimed={claimed} unit={itemWord(run.item)} label={t("ledger.label")}
        ride={{ at: ridePosition(run), bundles: Math.min(3, ahead) }}
        sky={withMe > 0 ? { big: withMe, words: claimed ? t("sky.yours") : t("sky.onRoad") } : {}} />
      <h1>{t("vol.myRun")}</h1>
      <RouteCard run={run} notices={notices} onChanged={onChanged} />
      <section className="run-head">
        <h2><span className="big">{run.size}</span> {itemName(run.item, run.size_label)}</h2>
        <p>{claimed ? t("vol.pickUpAt", { point: run.point_name }) : t("vol.haveWithYou")}</p>
      </section>
      <h2>{t("vol.stopsInOrder")}</h2>
      <ol className="route">
        <li className={claimed ? "next" : "passed"}>
          <span className="node" aria-hidden="true" />
          <div className="stop-body">
            {claimed && <p className="next-tag">{t("vol.next")}</p>}
            <p className="eyebrow">{t("card.from")}</p>
            <strong>{run.point_name}</strong>
            {claimed && (
              <>
                <Problem text={problem} />
                <Go disabled={busy} onClick={() => act(() => pickupLoad(run.load_id)).finally(onChanged)}>{busy ? t("app.wait") : t("vol.pickedUp")}</Go>
              </>
            )}
          </div>
        </li>
        {stops.map((stop, i) => (
          <li key={stop.stop_id} className={stop === next ? "next" : stop.status === "DELIVERED" ? "passed lamp" : stop.status === "PROPOSED" ? "offered" : undefined}>
            <span className="node" aria-hidden="true">{stop.status === "DELIVERED" ? "" : i + 1}</span>
            <div className="stop-body">
              {stop === next && <p className="next-tag">{t("vol.next")}</p>}
              <strong>{stop.shelter_name}</strong>, {stop.area}
              <p><span className="qty-inline">{stop.status === "DELIVERED" ? t("vol.handed", { done: stop.delivered_qty, qty: stop.qty }) : stop.qty}</span> · {stopStatus(stop.status)}</p>
              {stop === next && <DeliverStop stop={stop} onDelivered={onDelivered} onChanged={onChanged} />}
              {run.status === "IN_TRANSIT" && stop.status === "CONFIRMED" && (
                <>
                  <Problem text={cannot.problem} />
                  <Confirm label={t("vol.cantDeliver")} question={t("vol.cantDeliverQuestion", { qty: stop.qty, unit: itemWord(run.item), shelter: stop.shelter_name })}
                    yes={t("vol.cantDeliverYes")} keep={t("vol.keepStop")} busy={cannot.busy} onYes={() => cannot.run(() => rejectStop(stop.stop_id)).finally(onChanged)} />
                </>
              )}
            </div>
          </li>
        ))}
      </ol>
      {stops.length === 0 && <p>{t("vol.noStops")}</p>}
      {claimed && (
        <>
          {!sure && <button className="link quiet" onClick={() => setSure(true)}>{t("vol.release")}</button>}
          {sure && (
            <div className="row">
              <p>{t("vol.releaseText")}</p>
              <Go tone="berry" disabled={busy} onClick={() => act(() => releaseLoad(run.load_id)).finally(() => { setSure(false); onChanged(); })}>{t("vol.releaseYes")}</Go>
              <button className="link" onClick={() => setSure(false)}>{t("vol.keepLoad")}</button>
            </div>
          )}
        </>
      )}
    </>
  );
}

// "Run complete" is kept for this browser tab until the volunteer closes it or signs out.
const FINISHED = "blanket-run-finished";
const COUNTED = "blanket-run-finished-counted"; // the total counted up once already: a page reload does not count again
function savedFinish(): FinishedRun | null {
  try { return JSON.parse(sessionStorage.getItem(FINISHED) ?? "null"); } catch { return null; }
}
export function forgetFinishedRun() {
  sessionStorage.removeItem(FINISHED);
  sessionStorage.removeItem(COUNTED);
}

function RunComplete({ summary, onClose }: { summary: RunSummary; onClose: () => void }) {
  const [countUp] = useState(() => sessionStorage.getItem(COUNTED) !== summary.load_id);
  useEffect(() => { sessionStorage.setItem(COUNTED, summary.load_id); }, [summary.load_id]);
  const text = summaryText(summary, {
    to: (qty, shelter) => t("done.to", { qty, shelter }), delivered: t("done.delivered"), returned: (qty) => t("done.returned", { qty }),
  });
  const houses: HouseIn[] = summary.parts.map((p, i) => ({ key: `done:${i}:${p.shelter}`, name: p.shelter, type: "shelter", parts: [{ kind: "done", count: p.qty }] }));
  if (summary.returned > 0) houses.push({ key: "done:back", name: "", type: "point", parts: [{ kind: "back", count: summary.returned }] });
  return (
    <>
      <Scene tall houses={houses} label={t("done.title")} sky={{ big: summary.total, countUp, words: t("sky.delivered") }} />
      <section className="done-card" aria-labelledby="done-title">
        <h2 id="done-title">{t("done.title")}</h2>
        <p className="done-sum">{text} = {summary.total}</p>
        <p>{t("done.thanks")}</p>
        <Go onClick={onClose}>{t("done.dismiss")}</Go>
      </section>
    </>
  );
}

function LoadCard({ load, busy, onClaim }: { load: Load; busy: boolean; onClaim: () => void }) {
  return (
    <li className="load-card">
      <div className="load-top">
        <h2><span className="big">{load.match_qty}</span> {itemName(load.item, load.size_label)}</h2>
        <span className={`urgency u-${load.needed_by}`}>{urgencyName(load.needed_by)}</span>
      </div>
      <dl className="trip">
        <div><dt>{t("card.from")}</dt><dd>{load.point_name}</dd></div>
        <div><dt>{t("card.to")}</dt><dd>{load.shelter_name} <span className="km">· {t("card.km", { km: load.distance_km })}</span></dd></div>
      </dl>
      <Go disabled={busy} onClick={onClaim}>{busy ? t("app.wait") : t("vol.claim", { qty: load.match_qty })}</Go>
    </li>
  );
}

/** The top of the load list: the first load's shelter, with one dark window for each blanket it needs. The other
 *  loads are plain cards below, with no scene of their own. */
function LoadsScene({ first }: { first: Load | undefined }) {
  if (!first) return <Scene houses={[]} label={t("vol.loadsNear")} />;
  return (
    <Scene label={t("vol.loadsNear")} unit={itemWord(first.item)}
      houses={[{ key: `need:${first.load_id}`, name: first.shelter_name, type: "shelter", parts: [{ kind: "need", count: first.match_qty }] }]}
      sky={{ big: first.match_qty, words: urgencyName(first.needed_by) }} />
  );
}

export default function Volunteer({ profile, onApply, onSignedOut, roleChanged }: {
  profile: Profile; onApply: () => void; onSignedOut: () => void; roleChanged: () => Promise<boolean>;
}) {
  const [loads, setLoads] = useState<Load[] | null>(null);
  const [runs, setRuns] = useState<MyRuns | null>(null);
  const [notices, setNotices] = useState<Notice[]>([]);
  const [problem, setProblem] = useState("");
  const [claiming, setClaiming] = useState("");
  const claim = useAction();
  const [finished, setFinished] = useState(savedFinish);
  const delivered = (run: Run) => { // the answer of the deliver call, which already counts this stop
    const kept = rememberDelivery(profile.ref, run);
    sessionStorage.setItem(FINISHED, JSON.stringify(kept));
    setFinished(kept);
  };
  const closeSummary = () => { forgetFinishedRun(); setFinished(null); };

  const refresh = useCallback(() => backgroundRefresh(async () => {
    const [mine, open, news] = await Promise.all([getMyRuns(), getLoads(), getNotices()]);
    setRuns(mine); setLoads(open.loads); setNotices(news.notices); setProblem("");
  }, roleChanged, (error) => setProblem(problemText(error))), [roleChanged]);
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
  const summary = runs && !active ? runSummary(finished, profile.ref, runs) : null;
  return (
    <main>
      {org?.status === "PENDING" && <p className="notice">{t("vol.pending", { org: org.name })}</p>}
      {org?.status === "REJECTED" && <p className="notice">{t("vol.rejected", { org: org.name })}</p>}
      <Problem text={problem} />
      {!runs && !problem && <Placeholder />}
      {active && <MyRun run={active} notices={notices} onChanged={refresh} onDelivered={delivered} />}
      {summary && <RunComplete summary={summary} onClose={closeSummary} />}
      {runs && !active && (
        <>
          {!summary && <LoadsScene first={loads?.[0]} />}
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
      {runs && !active && <DeleteAccount onDeleted={onSignedOut} />}
    </main>
  );
}
