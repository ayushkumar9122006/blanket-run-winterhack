// Stage 7j: how often a screen asks the server for fresh data. Plain code with no browser calls: the timers and the
// "is the page visible" answer are handed in, so tests can drive it with a fake clock. usePace.ts does the browser part.
// PLAN.md: polling, no WebSockets.

export const FAST_MS = 2000;         // page visible
export const SLOW_MS = 15000;        // page hidden (another tab, a locked phone)
export const MAX_BACKOFF_MS = 10000; // after errors the wait grows 2, 4, 8, 10 seconds and stays there

/** Wait before the next refresh. `failures` is how many refreshes in a row went wrong (0 after a success). */
export function nextDelay(visible: boolean, failures: number): number {
  const backoff = Math.min(MAX_BACKOFF_MS, FAST_MS * 2 ** Math.min(failures, 10));
  return visible ? backoff : Math.max(SLOW_MS, backoff);
}

export type PaceDeps = {
  run: () => Promise<boolean>;      // one refresh; true if it worked
  visible: () => boolean;
  stopped: () => boolean;           // calls are switched off (account deletion): stop for good
  setTimer: (fn: () => void, ms: number) => unknown;
  clearTimer: (handle: unknown) => void;
};

export function createPacer(deps: PaceDeps) {
  let timer: unknown = null;
  let running = false;
  let done = false;
  let failures = 0;

  const clear = () => { if (timer !== null) { deps.clearTimer(timer); timer = null; } };

  async function go() {
    clear();
    if (done || running) return;              // never two refreshes at the same time
    if (deps.stopped()) { done = true; return; }
    running = true;
    let ok = false;
    try { ok = await deps.run(); } catch { ok = false; }
    running = false;
    if (done) return;
    if (deps.stopped()) { done = true; return; }
    failures = ok ? 0 : failures + 1;
    timer = deps.setTimer(go, nextDelay(deps.visible(), failures));
  }

  return {
    /** First refresh now, then keep going. */
    start: go,
    /** The page came back, got focus or the network returned: refresh now (ignored while one is running). */
    poke: go,
    /** Sign-out or the screen closed: no more refreshes, and the one in the air is not followed by another. */
    stop() { done = true; clear(); },
  };
}
