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
