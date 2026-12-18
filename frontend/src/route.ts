// Plain functions behind the "Your route changed" card and the delivery form. No React here, so they can be tested.
import type { Notice, Run, Stop } from "./api";

export const OFFER_MINUTES = 15;

/** Seconds left until `expiresAt`, never below 0. */
export function secondsLeft(expiresAt: string | undefined, now: number): number {
  if (!expiresAt) return 0;
  return Math.max(0, Math.ceil((Date.parse(expiresAt) - now) / 1000));
}

/** "14 min 32 s" or "45 s". `words` lets the screen say "मिनट" and "सेकंड" instead. */
export function timeLeftText(seconds: number, words = { min: "min", s: "s" }): string {
  const minutes = Math.floor(seconds / 60);
  return minutes > 0 ? `${minutes} ${words.min} ${String(seconds % 60).padStart(2, "0")} ${words.s}` : `${seconds} ${words.s}`;
}

/** Stops the volunteer still has to answer. An offer whose 15 minutes ran out is gone, even before the server says so. */
export function openOffers(run: Run, now: number): Stop[] {
  return run.stops.filter((s) => s.status === "PROPOSED" && secondsLeft(s.expires_at, now) > 0);
}

export type RouteChange = {
  kind: "offers" | "nothing" | "return" | "none";
  unassigned: number;
};

/** What the volunteer must decide: answer offers, or choose what to do with items that have no shelter. */
export function routeState(run: Run, now: number): RouteChange {
  if (run.status !== "IN_TRANSIT") return { kind: "none", unassigned: 0 };
  if (openOffers(run, now).length > 0) return { kind: "offers", unassigned: run.unassigned };
  if (run.return_requested) return { kind: "return", unassigned: run.unassigned };
  if (run.unassigned > 0) return { kind: "nothing", unassigned: run.unassigned };
  return { kind: "none", unassigned: 0 };
}

/** The newest ROUTE_CHANGED notice of this load. Notices come newest first. */
export function latestChange(notices: Notice[], loadId: string): Notice | undefined {
  return notices.find((n) => n.type === "ROUTE_CHANGED" && n.data.load_id === loadId);
}

/** One plain sentence about what the shelter changed, for example "Asha Night Shelter now needs 8, not 20." */
export type ChangeWords = { cancelled: (shelter: string) => string; reduced: (shelter: string, now: number, was: number) => string };
const ENGLISH: ChangeWords = {
  cancelled: (shelter) => `${shelter} cancelled its request.`,
  reduced: (shelter, now, was) => `${shelter} now needs ${now}, not ${was}.`,
};
export function changeText(notice: Notice | undefined, words: ChangeWords = ENGLISH): string {
  if (!notice) return "";
  const d = notice.data;
  return d.cancelled ? words.cancelled(d.shelter_name) : words.reduced(d.shelter_name, d.new_needed, d.old_needed);
}

/** The delivery form's number follows the stop. It changes only when the stop's quantity really changes,
 *  so the 5-second refresh never overwrites what the volunteer is typing. */
export type QtyForm = { text: string; basis: number };
export const startQty = (stopQty: number): QtyForm => ({ text: String(stopQty), basis: stopQty });
export function followStop(form: QtyForm, stopQty: number): QtyForm {
  return form.basis === stopQty ? form : startQty(stopQty);
}

/** "Run complete": built from the Load that the LAST deliver call returned, because a refresh taken just before can
 *  still show the final stop as undelivered. Only delivered_qty counts. Returned items come from the closed load. */
export type FinishedRun = { ref: string; load_id: string; size: number; returned: number; status: Run["status"]; stops: Pick<Stop, "shelter_name" | "delivered_qty">[] };
export type RunSummary = { load_id: string; parts: { shelter: string; qty: number }[]; delivered: number; returned: number; total: number };

/** What to keep from a deliver answer, and for whom. */
export function rememberDelivery(ref: string, run: Run): FinishedRun {
  return { ref, load_id: run.load_id, size: run.size, returned: run.returned, status: run.status,
    stops: run.stops.filter((s) => s.delivered_qty > 0).map((s) => ({ shelter_name: s.shelter_name, delivered_qty: s.delivered_qty })) };
}

/** The summary once the run is over and only for the volunteer who did it; otherwise null. */
export function runSummary(saved: FinishedRun | null, ref: string, runs: { active: { load_id: string } | null; past: { load_id: string; status: string; returned: number }[] }): RunSummary | null {
  if (!saved || saved.ref !== ref || runs.active?.load_id === saved.load_id) return null;
  const closed = runs.past.find((p) => p.load_id === saved.load_id && p.status === "CLOSED");
  if (saved.status !== "CLOSED" && !closed) return null; // still waiting, for example for the keeper to confirm a return
  const parts = saved.stops.map((s) => ({ shelter: s.shelter_name, qty: s.delivered_qty }));
  const delivered = parts.reduce((sum, p) => sum + p.qty, 0);
  const returned = closed ? closed.returned : saved.returned;
  return { load_id: saved.load_id, parts, delivered, returned, total: delivered + returned };
}

/** "8 to Lantern House + 12 to Asha Night Shelter", or "8 + 5 delivered, 7 returned" when some came back.
 *  The screen adds " = 20" itself, so the total can count up. */
export type SummaryWords = { to: (qty: number, shelter: string) => string; delivered: string; returned: (qty: number) => string };
const SUMMARY_EN: SummaryWords = { to: (qty, shelter) => `${qty} to ${shelter}`, delivered: "delivered", returned: (qty) => `${qty} returned` };
export function summaryText(summary: RunSummary, words: SummaryWords = SUMMARY_EN): string {
  if (summary.returned === 0) return summary.parts.map((p) => words.to(p.qty, p.shelter)).join(" + ");
  const delivered = summary.parts.map((p) => p.qty).join(" + ");
  return delivered ? `${delivered} ${words.delivered}, ${words.returned(summary.returned)}` : words.returned(summary.returned);
}
