// The blanket strip: plain functions behind the load ledger. No React here, so they can be tested.
import type { Run } from "./api";

/** done = delivered, moving = on the way (or promised before pickup), offered = waiting for the volunteer,
 *  open = not assigned or still needed, back = returned. Each kind has its own colour and its own pattern. */
export type BandKind = "done" | "moving" | "offered" | "open" | "back";
export type Band = { key: string; kind: BandKind; value: number; label: string };

export type BandWords = { delivered: string; moving: string; offered: string; notAssigned: string; returned: string };

/** My run: one band per stop, so a split from 20 into 8 and 12 shows as two bands. Parts that are 0 are left out.
 *  Delivered stops count delivered_qty; the rest of a part delivery is already in `unassigned`. */
export function runBands(run: Pick<Run, "unassigned" | "returned" | "stops">, words: BandWords): Band[] {
  const bands: Band[] = [];
  for (const s of run.stops) {
    if (s.status === "CANCELLED") continue;
    const delivered = s.status === "DELIVERED";
    const kind: BandKind = delivered ? "done" : s.status === "PROPOSED" ? "offered" : "moving";
    const word = delivered ? words.delivered : kind === "offered" ? words.offered : words.moving;
    bands.push({ key: s.stop_id, kind, value: delivered ? s.delivered_qty : s.qty, label: `${s.shelter_name}: ${word}` });
  }
  bands.push({ key: "open", kind: "open", value: run.unassigned, label: words.notAssigned });
  bands.push({ key: "back", kind: "back", value: run.returned, label: words.returned });
  return bands.filter((b) => b.value > 0);
}

/** Remembers which bands were on screen, to decide which ones animate. Bands present at the first drawing never
 *  animate, and an unchanged refresh changes nothing, so the 5-second refresh never replays an animation. */
export type BandMemory = { seen: Map<string, BandKind>; entered: Set<string>; filled: Set<string> };

export function rememberBands(memory: BandMemory | null, bands: Band[]): BandMemory {
  if (!memory) return { seen: new Map(bands.map((b) => [b.key, b.kind])), entered: new Set(), filled: new Set() };
  const seen = new Map<string, BandKind>();
  const entered = new Set(memory.entered);
  const filled = new Set(memory.filled);
  for (const b of bands) {
    const before = memory.seen.get(b.key);
    if (before === undefined) entered.add(b.key);              // a new band: it grows in (the split)
    else if (before !== "done" && b.kind === "done") filled.add(b.key); // a delivery was saved: it fills
    seen.set(b.key, b.kind);
  }
  for (const key of entered) if (!seen.has(key)) entered.delete(key); // gone: may grow in again later
  return { seen, entered, filled };
}
