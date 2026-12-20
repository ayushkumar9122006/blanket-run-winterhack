// The snowy scene from the design reference: night sky, moon, far town, houses with snow on the roof, the ground,
// the e-rickshaw, and falling snow. One window is one blanket. All drawing is SVG, CSS classes and React style
// properties (set through the DOM), never a style="" attribute in an HTML string, so the CSP can stay strict.
import { useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import { startSnow, calm, type Snow } from "./snow";
import { buildTown, rememberWindows, totalsByKind, windowKey, type HouseIn, type Part, type WindowKind, type WindowMemory } from "./town";
import { t } from "./text";

/** Snow on the roof, the top of a house and of every main button. */
export function Cap({ className = "cap" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 350 24" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      <path fill="#fff" d="M4 13C2 5 12 3 26 4 60 0 92 5 130 2 170 0 210 5 250 2 290 0 320 2 338 4 348 5 349 11 345 14 340 19 333 13 325 14 314 15 314 22 304 21 294 20 296 13 280 13 250 12 246 17 232 16 214 15 214 11 190 12 170 13 168 20 154 20 141 20 142 12 122 12 96 12 96 16 82 16 66 16 68 12 52 13 40 14 40 23 29 22 19 21 22 13 14 15 9 17 5 17 4 13Z" />
    </svg>
  );
}

function FarTown() {
  return (
    <svg className="far" viewBox="0 0 2340 150" aria-hidden="true" focusable="false">
      {[0, 1, 2, 3, 4, 5].map((n) => <FarBlock key={n} x={n * 390} />)}
    </svg>
  );
}

/** One 390-wide block of the far town. Wide screens repeat it sideways instead of stretching it. */
function FarBlock({ x }: { x: number }) {
  return (
    <g transform={`translate(${x} 0)`}>
      <path fill="#5487c8" d="M0 150V92h34V74h40v22h26v54ZM196 150V88h30V70h44v26h36V80h42v18h42v52Z" />
      <path fill="#6f9fd8" d="M84 150C86 92 104 48 138 44c34 4 52 48 54 106Z" />
      <path fill="none" stroke="#f5f9ff" strokeWidth="4" d="M88 128c34 12 72 4 98-16M98 90c26 10 54 4 76-10" />
      <path fill="#f5f9ff" d="M108 72c6-16 18-27 30-28 12 1 24 12 30 28-8 4-12-3-20 0s-12 5-20 1-13 3-20-1ZM34 74h40v6H34ZM226 70h44v6h-44ZM306 80h42v6h-42Z" />
    </g>
  );
}

/** The snow hills. On a phone one tile fills the width. On wider screens the tiles repeat, every second one mirrored so
 *  the hills join, instead of one tile being stretched (see the Stage 7e rules in styles.css). */
function Ground() {
  return (
    <div className="ground" aria-hidden="true">
      {[0, 1, 2, 3].map((n) => (
        <svg key={n} viewBox="0 0 390 74" preserveAspectRatio="none" focusable="false">
          <path fill="#d4e6f9" d="M0 22C60 4 120 30 190 18 260 6 320 28 390 12V74H0Z" />
          <path fill="#f5f9ff" d="M0 50C70 34 130 60 210 48 280 38 330 58 390 46V74H0Z" />
        </svg>
      ))}
    </div>
  );
}

/** The e-rickshaw carrying the bundles. */
function Ride({ bundles }: { bundles: number }) {
  return (
    <svg viewBox="0 0 84 62" width="84" height="62" aria-hidden="true" focusable="false">
      <path fill="#fff2bd" opacity=".55" d="M72 36 84 28V56L72 44Z" />
      <path fill="#0f8f6f" d="M8 30h56l8 8v12H8Z" />
      <path fill="none" stroke="#0d2152" strokeWidth="3" d="M11 32V12M60 32 54 12" />
      <path fill="#0d2152" d="M5 10h54l4 5H5Z" />
      <path fill="#fff" d="M3 11C3 4 12 6 18 5s14-3 22-1 20-1 22 6c-4 3-8-1-13 1s-9 1-14-1-9 3-15 1S6 14 3 11Z" />
      {[0, 1, 2].map((i) => i < bundles && <rect key={i} x={14 + i * 11} y="18" width="10" height="13" rx="3" fill={["#ffc243", "#c9185b", "#bfe3ff"][i]} />)}
      <circle cx="20" cy="52" r="8" fill="#10264f" /><circle cx="20" cy="52" r="3" fill="#fff" />
      <circle cx="62" cy="52" r="8" fill="#10264f" /><circle cx="62" cy="52" r="3" fill="#fff" />
    </svg>
  );
}

/** The words for each kind of window. `claimed`: before pickup nothing is on the road yet, only promised. */
export function kindWord(kind: WindowKind, claimed = false): string {
  return {
    need: t("ledger.needed"), way: claimed ? t("ledger.promised") : t("ledger.onTheWay"), offer: t("ledger.offered"),
    done: t("ledger.delivered"), free: t("ledger.notAssigned"), back: t("ledger.returned"),
  }[kind];
}

/** The text key: every number in words, so meaning never depends on colour alone. Real numbers from the server. */
export function Key({ parts, claimed = false, unit, label, example = false }: { parts: Part[]; claimed?: boolean; unit?: string; label?: string; example?: boolean }) {
  const shown = parts.filter((p) => p.count > 0);
  if (shown.length === 0) return null;
  return (
    <ul className="key" aria-label={label ?? t("ledger.label")}>
      {shown.map((p) => <li key={p.kind}><i className={`sw w-${p.kind}`} aria-hidden="true" />{example ? t("welcome.exampleKey", { n: p.count }) : <><b>{p.count}</b> {kindWord(p.kind, claimed)}{unit ? ` ${unit}` : ""}</>}</li>)}
    </ul>
  );
}

/** The sky: a big number in Modak (always the digits 0-9), a few words under it, or a title. `countUp` counts the
 *  number up from 0 once (only "Run complete" uses it). */
type Sky = { big?: number | null; words?: ReactNode; title?: ReactNode; countUp?: boolean };

/** One snowy scene. Only one per page has snow and animation; lists below it are plain rows. */
export function Scene({ houses, sky = {}, ride, tall = false, claimed = false, unit, label, example = false, children }: {
  houses: HouseIn[]; sky?: Sky; ride?: { at: number; bundles: number } | null; tall?: boolean; claimed?: boolean; unit?: string;
  label?: string; example?: boolean; children?: ReactNode; // example: the start page's invented numbers say "Example"
}) {
  const town = buildTown(houses);
  const memory = useRef<WindowMemory | null>(null);
  memory.current = rememberWindows(memory.current, town.houses);
  const { lit } = memory.current;
  const houseKeys = town.houses.map((h) => h.key).join("|");
  const shownHouses = useRef<string | null>(null);
  const root = useRef<HTMLElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const snow = useRef<Snow | null>(null);
  const places = useRef<DOMRect[]>([]);
  const seenLit = useRef<Set<string> | null>(null);

  // A real change (a window newly lit, or the run-complete count) brings the scene into view so its animation is
  // seen. A refresh that changed nothing never scrolls, and neither does anything while someone is typing.
  useEffect(() => {
    const before = seenLit.current;
    seenLit.current = new Set(lit);
    const fresh = before ? [...lit].some((k) => !before.has(k)) : !!sky.countUp;
    if (fresh) bringIntoView(root.current);
  });

  useEffect(() => {
    if (!canvas.current) return;
    const started = startSnow(canvas.current, 1150);
    snow.current = started.snow;
    return started.stop;
  }, []);

  // The route changed: a gust of wind, and the windows that now belong to another house fly there (FLIP).
  // This runs only when a new house appeared, never on a refresh that changed nothing.
  useLayoutEffect(() => {
    const windows = [...(root.current?.querySelectorAll<HTMLElement>(".w") ?? [])];
    const now = windows.map((w) => w.getBoundingClientRect());
    const before = shownHouses.current;
    const split = !!before && houseKeys.split("|").some((k) => k && !before.split("|").includes(k));
    shownHouses.current = houseKeys;
    if (split) bringIntoView(root.current);
    if (split && !calm()) {
      if (snow.current) snow.current.wind = 11;
      windows.forEach((w, i) => {
        const was = places.current[i];
        if (!was) return;
        const dx = was.left - now[i].left;
        const dy = was.top - now[i].top;
        if (Math.hypot(dx, dy) <= 4) return;
        w.animate([
          { transform: `translate(${dx}px,${dy}px)` },
          { transform: `translate(${dx * 0.45}px,${dy * 0.5 - 70}px) scale(1.5) rotate(20deg)`, offset: 0.55 },
          { transform: "none" },
        ], { duration: 950, delay: 250 + i * 45, easing: "cubic-bezier(.4,0,.2,1)", fill: "backwards" });
      });
    }
    places.current = now;
  });

  const totals = totalsByKind(houses);
  const summary = town.houses.map((h) => `${h.name}: ${totalsByKind([h]).map((p) => example ? t("welcome.exampleKey", { n: p.count }) : `${p.count} ${kindWord(p.kind, claimed)}`).join(", ")}`).join(". ");
  let order = 0;
  return (
    <>
      <section ref={root} className={`scene${tall ? " tall" : ""}${town.houses.length > 1 ? " many" : ""}${town.houses.length === 0 ? " bare" : ""}`} aria-label={label}>
        <div className="moon" aria-hidden="true" />
        <FarTown />
        {(sky.big != null || sky.words || sky.title) && (
          <div className="say">
            {sky.big != null && (sky.countUp
              ? <b className="sky-n count counting" aria-hidden="true" style={{ "--to": sky.big } as React.CSSProperties} />
              : <b className="sky-n" aria-hidden="true">{sky.big}</b>)}
            {sky.title && <strong className="sky-title">{sky.title}</strong>}
            {sky.words && <span>{sky.big != null && <span className="sr-only">{sky.big} </span>}{sky.words}</span>}
          </div>
        )}
        {town.houses.length > 0 && (
          <div className="houses" role="img" aria-label={summary}>
            {town.houses.map((h, n) => (
              <div key={h.key} className={`house h-${h.type === "point" ? "point" : n % 2 ? "b" : "a"}`}>
                <Cap />
                <div className={`wins c${h.cols}`}>
                  {h.windows.map((kind, i) => {
                    const k = windowKey(h.key, i);
                    const on = lit.has(k);
                    return <div key={k} className={`w w-${kind}${on ? " lit" : ""}`} style={on ? ({ "--n": order++ } as React.CSSProperties) : undefined} />;
                  })}
                </div>
                <div className="sign">{h.name}</div>
                <div className={`spill${h.windows.some((w) => w === "done") ? " on" : ""}`} />
              </div>
            ))}
          </div>
        )}
        <Ground />
        {ride && <div className="ride" style={{ "--p": ride.at } as React.CSSProperties}><Ride bundles={ride.bundles} /></div>}
        <canvas ref={canvas} aria-hidden="true" />
      </section>
      {(totals.length > 0 || town.perWindow) && (
        <div className="town-key">
          <Key parts={totals} claimed={claimed} example={example} />
          {town.perWindow && <p className="scale">{t("town.scale", { n: town.perWindow, unit: unit ?? t("item.blanket") })}</p>}
        </div>
      )}
      {children}
    </>
  );
}

function bringIntoView(scene: HTMLElement | null) {
  if (!scene) return;
  const typing = document.activeElement?.matches("input, textarea, select, [contenteditable]");
  const box = scene.getBoundingClientRect();
  if (typing || (box.top >= 0 && box.bottom <= window.innerHeight)) return;
  scene.scrollIntoView({ behavior: calm() ? "auto" : "smooth", block: "start" });
}

/** Pressing a main button shakes its snow off. The click is handled first and at once: the snow is only a picture
 *  and never delays the request. Bits of snow fly in a layer of their own, outside the button React draws. */
export function shakeSnow(button: HTMLElement) {
  if (calm()) return;
  const cap = button.querySelector<SVGElement>(".cap");
  cap?.animate([
    { transform: "none", opacity: 1 },
    { transform: "translateY(34px) scaleY(.5)", opacity: 0, offset: 0.3 },
    { transform: "translateY(-6px)", opacity: 0, offset: 0.75 },
    { transform: "none", opacity: 1 },
  ], { duration: 1600, easing: "ease-in" });
  const box = button.getBoundingClientRect();
  const layer = document.createElement("div");
  layer.className = "bits";
  layer.style.left = `${box.left}px`;
  layer.style.top = `${box.top}px`;
  layer.style.width = `${box.width}px`;
  document.body.append(layer);
  for (let i = 0; i < 18; i++) {
    const bit = document.createElement("i");
    bit.className = "bit";
    bit.style.left = `${(i + 0.5) * 5.5}%`;
    layer.append(bit);
    const s = 0.4 + Math.random() * 0.9;
    bit.animate([
      { transform: `scale(${s})` },
      { transform: `translate(${(Math.random() - 0.5) * 50}px,-${8 + Math.random() * 26}px) scale(${s})`, offset: 0.3 },
      { transform: `translate(${(Math.random() - 0.5) * 90}px,${70 + Math.random() * 50}px) scale(${s * 0.4})`, opacity: 0 },
    ], { duration: 560 + Math.random() * 200, fill: "forwards", easing: "ease-in" });
  }
  setTimeout(() => layer.remove(), 900);
}

type GoProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { tone?: "night" | "berry" };

/** The main button of a screen: dark, with snow on top. `tone="berry"` for the route-change and delete answers. */
export function Go({ tone = "night", className = "", onClick, children, ...rest }: GoProps) {
  return (
    <button {...rest} className={`go${tone === "berry" ? " pink" : ""} ${className}`.trim()}
      onClick={(e) => { onClick?.(e); shakeSnow(e.currentTarget); }}>
      <Cap />{children}
    </button>
  );
}
