// Stage 7j: the browser part of the refresh. One hook replaces the five setInterval timers. The rules are in pace.ts.
import { useEffect, useRef } from "react";
import { callsAreStopped } from "./api";
import { createPacer } from "./pace";

/** Calls `refresh` now and then (2 s visible, 15 s hidden), at once when the page is shown again, gets focus or goes
 *  online. `refresh` says whether it worked (false makes the wait longer). It is never called twice at the same time. */
export function usePace(refresh: () => Promise<boolean>) {
  const latest = useRef(refresh);
  latest.current = refresh; // a new function each render must not restart the timing
  useEffect(() => {
    const visible = () => document.visibilityState === "visible";
    const pacer = createPacer({
      run: () => latest.current(), visible, stopped: callsAreStopped,
      setTimer: (fn, ms) => setTimeout(fn, ms), clearTimer: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    });
    const wake = () => { if (visible()) pacer.poke(); };
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("focus", wake);
    window.addEventListener("online", wake);
    pacer.start();
    return () => {
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("focus", wake);
      window.removeEventListener("online", wake);
      pacer.stop();
    };
  }, []);
}
