// The town: plain functions behind the snowy scene. No React here, so they can be tested.
// One window is one blanket. The server's numbers are always the real ones; windows are only a picture of them.
import type { Run, Stop } from "./api";

/** need = still needed (dark), way = on the way or promised (ice blue), offer = offered, waiting for a yes (pink),
 *  done = delivered (yellow, lit), free = with the volunteer but not assigned (white outline), back = returned (grey). */
export type WindowKind = "need" | "way" | "offer" | "done" | "free" | "back";
export const KIND_ORDER: WindowKind[] = ["done", "way", "offer", "need", "free", "back"];

export type Part = { kind: WindowKind; count: number };
/** point = the collection point, shelter = a house that asked for blankets. */
export type HouseIn = { key: string; name: string; type: "shelter" | "point"; parts: Part[] };
export type House = HouseIn & { windows: WindowKind[]; cols: number };
export type Town = { houses: House[]; total: number; perWindow: number | null };

export const MAX_WINDOWS = 40;

/** Up to 40 windows in all. Above 40 every part is drawn in proportion (largest remainder), and a part that is not 0
 *  always keeps at least one window, so nothing that exists disappears from the picture. */
export function scaleCounts(counts: number[], max = MAX_WINDOWS): number[] {
  const total = counts.reduce((a, b) => a + b, 0);
  if (total <= max) return counts.slice();
  const nonZero = counts.filter((c) => c > 0).length;
  const room = max - nonZero; // one window is kept for each part first
  const exact = counts.map((c) => (c > 0 ? (c / total) * room : 0));
  const out = counts.map((c, i) => (c > 0 ? 1 + Math.floor(exact[i]) : 0));
  let left = max - out.reduce((a, b) => a + b, 0);
  const order = counts.map((_, i) => i).filter((i) => counts[i] > 0)
    .sort((a, b) => (exact[b] - Math.floor(exact[b])) - (exact[a] - Math.floor(exact[a])) || counts[b] - counts[a]);
  for (let k = 0; left > 0; k = (k + 1) % order.length, left--) out[order[k]]++;
  return out;
}

/** How many columns a house gets: narrow enough that three houses fit on a 360 px phone. */
export function columnsFor(windows: number, houses: number): number {
  const widest = houses >= 3 ? 3 : houses === 2 ? 4 : 5;
  return Math.max(2, Math.min(widest, Math.ceil(Math.sqrt(windows * 1.3))));
}

export function buildTown(input: HouseIn[]): Town {
  const houses = input.filter((h) => h.parts.some((p) => p.count > 0));
  const flat = houses.flatMap((h) => h.parts.map((p) => p.count));
  const total = flat.reduce((a, b) => a + b, 0);
  const scaled = scaleCounts(flat);
  let i = 0;
  const built = houses.map((h) => {
    const windows = h.parts.flatMap((p) => Array<WindowKind>(scaled[i++]).fill(p.kind));
    return { ...h, windows, cols: columnsFor(windows.length, houses.length) };
  });
  return { houses: built, total, perWindow: total > MAX_WINDOWS ? Math.round(total / MAX_WINDOWS) : null };
}

/** Every count by kind, for the text key. These are the real numbers, never the scaled ones. */
export function totalsByKind(houses: HouseIn[]): Part[] {
  const sums = new Map<WindowKind, number>();
  for (const h of houses) for (const p of h.parts) sums.set(p.kind, (sums.get(p.kind) ?? 0) + p.count);
  return KIND_ORDER.map((kind) => ({ kind, count: sums.get(kind) ?? 0 })).filter((p) => p.count > 0);
}

/** My run: one house per stop (a split from 20 into 8 and 12 shows as two houses), and the collection point when
 *  some items have no shelter or came back. A part delivery counts delivered_qty; its rest is already `unassigned`. */
export function runHouses(run: Pick<Run, "point_name" | "unassigned" | "returned" | "stops" | "load_id">): HouseIn[] {
  const houses: HouseIn[] = [];
  for (const s of run.stops) {
    if (s.status === "CANCELLED") continue;
    const kind: WindowKind = s.status === "DELIVERED" ? "done" : s.status === "PROPOSED" ? "offer" : "way";
    const count = s.status === "DELIVERED" ? s.delivered_qty : s.qty;
    const same = houses.find((h) => h.key === `shelter:${s.request_id}`); // the same shelter twice: one house
    if (same) same.parts.push({ kind, count });
    else houses.push({ key: `shelter:${s.request_id}`, name: s.shelter_name, type: "shelter", parts: [{ kind, count }] });
  }
  const point = [{ kind: "free" as const, count: run.unassigned }, { kind: "back" as const, count: run.returned }];
  if (point.some((p) => p.count > 0)) houses.push({ key: `point:${run.load_id}`, name: run.point_name, type: "point", parts: point });
  return houses;
}

/** A load without its stops (keeper and admin lists): one house for the whole load. */
export function loadHouse(key: string, name: string, l: { delivered: number; assigned: number; unassigned: number; returned: number }): HouseIn {
  return { key, name, type: "shelter", parts: [
    { kind: "done", count: l.delivered }, { kind: "way", count: l.assigned }, { kind: "free", count: l.unassigned }, { kind: "back", count: l.returned },
  ] };
}

/** A shelter's request: delivered, on the way (reserved), still needed (open). */
export function requestHouse(key: string, name: string, r: { delivered: number; reserved: number; open: number }): HouseIn {
  return { key, name, type: "shelter", parts: [{ kind: "done", count: r.delivered }, { kind: "way", count: r.reserved }, { kind: "need", count: r.open }] };
}

/** Where the e-rickshaw stands, in percent of the scene's width: at the point before pickup, then one step further
 *  for each delivered stop. */
export function ridePosition(run: Pick<Run, "status" | "stops">): number {
  if (run.status === "CLAIMED") return 2;
  if (run.status === "CLOSED") return 76;
  const live = run.stops.filter((s) => s.status !== "CANCELLED");
  const done = live.filter((s) => s.status === "DELIVERED").length;
  return Math.round(24 + (48 * done) / Math.max(1, live.length));
}

/** Remembers the windows on screen, to decide which ones light up. Windows present at the first drawing never
 *  animate, and an unchanged refresh changes nothing, so the 5-second refresh never replays an animation.
 *  `split` is true when a new house appears next to houses that were already there (the route changed). */
export type WindowMemory = { kinds: Map<string, WindowKind>; houses: Set<string>; lit: Set<string>; split: boolean };

export function windowKey(houseKey: string, index: number): string {
  return `${houseKey}#${index}`;
}

export function rememberWindows(memory: WindowMemory | null, houses: Pick<House, "key" | "windows">[]): WindowMemory {
  const kinds = new Map<string, WindowKind>();
  for (const h of houses) h.windows.forEach((kind, i) => kinds.set(windowKey(h.key, i), kind));
  const keys = new Set(houses.map((h) => h.key));
  if (!memory) return { kinds, houses: keys, lit: new Set(), split: false };
  const lit = new Set([...memory.lit].filter((k) => kinds.get(k) === "done")); // a window that is no longer lit may light again
  for (const [k, kind] of kinds) if (kind === "done" && memory.kinds.has(k) && memory.kinds.get(k) !== "done") lit.add(k);
  const split = memory.houses.size > 0 && [...keys].some((k) => !memory.houses.has(k));
  return { kinds, houses: keys, lit, split };
}

/** The one-tap delivery: the number on the button is the number that is sent. Nothing is read again in between. */
export function deliverAllOf(stop: Pick<Stop, "stop_id" | "qty">): { stopId: string; qty: number } {
  return { stopId: stop.stop_id, qty: stop.qty };
}

/** Runs one action at a time. A second tap while the first is still running is ignored, even within the same frame
 *  (before the screen could show the button as busy). */
export function oneAtATime() {
  let running = false;
  return async function run<T>(work: () => Promise<T>): Promise<T | undefined> {
    if (running) return undefined;
    running = true;
    try { return await work(); } finally { running = false; }
  };
}
