// Stage 7h: the phone Back gesture stays inside the app.
// Plain functions only, no browser calls (tests/back.test.ts checks that). useBack.ts does the browser part.
//
// Idea: every screen that opens OVER another one is a "step" with a unique name. The open steps form a stack.
// Each step adds one browser history entry that holds only { step, depth }: a screen name and a count.
// Never a choice, email, role or any data about a person.

export type Stack = readonly string[];
export type HistoryMark = { step: string; depth: number };

/** A step opens. Opening one that is already open changes nothing. */
export function open(stack: Stack, name: string): Stack {
  return stack.includes(name) ? stack : [...stack, name];
}

/** What to write into the new history entry after `open`. */
export function markFor(stack: Stack): HistoryMark {
  return { step: stack[stack.length - 1] ?? "", depth: stack.length };
}

/** The app itself closes a step (Cancel, Done, a link). Everything opened above it goes too.
 *  `back` is how many history entries to walk back so the browser history matches the stack again. */
export function close(stack: Stack, name: string): { stack: Stack; back: number } {
  const at = stack.indexOf(name);
  return at < 0 ? { stack, back: 0 } : { stack: stack.slice(0, at), back: stack.length - at };
}

/** The depth stored in a history entry. Anything that is not our mark (null, other pages' data) is the first screen, 0. */
export function depthOf(state: unknown): number {
  const depth = (state as { depth?: unknown } | null)?.depth;
  return typeof depth === "number" && Number.isInteger(depth) && depth > 0 ? depth : 0;
}

/** The browser moved to a history entry of depth `depth` (Back, Forward or a gesture).
 *  - Lower than our stack: the top steps close; `closed` lists them, top first.
 *  - Higher (Forward, or a stale entry): the app never goes forward, so `snap` says how far to walk back.
 *  - Equal: nothing to do (this is also what a walk we asked for ends with). */
export function moved(stack: Stack, depth: number): { stack: Stack; closed: string[]; snap: number } {
  if (depth < stack.length) return { stack: stack.slice(0, depth), closed: stack.slice(depth).reverse(), snap: 0 };
  return { stack, closed: [], snap: depth > stack.length ? stack.length - depth : 0 };
}

/** A page that starts on an entry of depth n (a reload in the middle of a step) walks back to the first screen,
 *  so a reload always shows a safe screen and Back from it behaves like on a new visit. Negative number or 0. */
export function startWalk(state: unknown): number {
  const depth = depthOf(state);
  return depth === 0 ? 0 : -depth;
}
