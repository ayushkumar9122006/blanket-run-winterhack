// Stage 7h: the browser part of the Back gesture. The rules are in back.ts (plain, tested); this file only calls the browser.
// A screen that opens over another one calls useBackStep(name, isOpen, close). While it is open there is one extra history
// entry, so Back (button or swipe) closes the screen instead of leaving the app. The entry holds { step, depth } only.
import { useEffect, useRef } from "react";
import { close, depthOf, markFor, moved, open, startWalk, type Stack } from "./back";

let stack: Stack = [];
const closers = new Map<string, () => void>();
let waiting: string[] = [];   // steps that opened while the history was still walking; they open when it stops
let walking = false;
let walkTimer: ReturnType<typeof setTimeout> | undefined;

function walk(by: number) {
  walking = true;
  clearTimeout(walkTimer);
  walkTimer = setTimeout(finishWalk, 1500); // if the browser never answers, do not block new steps for ever
  history.go(by);
}

function finishWalk() {
  walking = false;
  clearTimeout(walkTimer);
  const later = waiting;
  waiting = [];
  later.forEach((name) => { if (closers.has(name)) openNow(name); });
}

function openNow(name: string) {
  if (walking) { if (!waiting.includes(name)) waiting.push(name); return; }
  const next = open(stack, name);
  if (next === stack) return;
  stack = next;
  history.pushState(markFor(stack), "");
}

function release(name: string) {
  closers.delete(name);
  waiting = waiting.filter((n) => n !== name);
  const done = close(stack, name);
  stack = done.stack;
  if (done.back > 0) walk(-done.back);
}

function onPop() {
  const result = moved(stack, depthOf(history.state));
  stack = result.stack;
  if (result.snap !== 0) { walk(result.snap); return; }
  result.closed.forEach((name) => closers.get(name)?.()); // top first; each one shows the screen below it
  if (walking) finishWalk();
}

/** Call once before the first screen. Also sends a page that was reloaded in the middle of a step back to its first screen. */
export function initBack() {
  window.addEventListener("popstate", onPop);
  const by = startWalk(history.state);
  if (by !== 0) walk(by);
}

/** While `isOpen` is true this screen has its own history entry. `onBack` must close the screen (set its flag to false).
 *  When the app closes the screen itself (Cancel, Done), the extra entry is removed again. `name` must be unique among
 *  the screens that can be open at the same time. */
export function useBackStep(name: string, isOpen: boolean, onBack: () => void) {
  const latest = useRef(onBack);
  latest.current = onBack;
  useEffect(() => {
    if (!isOpen) return;
    closers.set(name, () => latest.current());
    openNow(name);
    return () => release(name);
  }, [name, isOpen]);
}
