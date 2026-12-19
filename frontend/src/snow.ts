// Falling snow on one canvas per scene, from the design reference: two layers of round flakes, and a few real
// six-armed crystals near the eye. It is a winter theme only, not the weather in Patna.
// Cheap on a small phone: few flakes, at most 1.5 device pixels per CSS pixel, one shared animation loop, and no
// drawing at all while the tab is hidden or the scene is off screen. With reduced motion it draws one still frame.

type Flake = { x: number; y: number; z: number; r: number; v: number; p: number; crystal: boolean };

export const calm = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A slow phone (4 cores or fewer, or 2 GB or less) gets about half the flakes and fewer crystals. */
function slowDevice(): boolean {
  const nav = navigator as Navigator & { deviceMemory?: number };
  return (nav.hardwareConcurrency ?? 8) <= 4 || (nav.deviceMemory ?? 8) <= 2;
}

export class Snow {
  private g: CanvasRenderingContext2D | null; // null when the browser gives no 2D drawing: the page then simply has no snow
  private w = 0;
  private h = 0;
  private flakes: Flake[] = [];
  private slow = slowDevice();
  wind = 0.25;
  visible = true;

  constructor(private canvas: HTMLCanvasElement, private areaPerFlake = 1400) {
    this.g = canvas.getContext("2d");
    this.size();
  }

  size() {
    if (!this.g) return;
    // Stage 7f: on a big window the page is zoomed (CSS zoom on <html>). getBoundingClientRect then reports screen pixels,
    // offsetWidth reports page pixels. Flakes are drawn in page pixels (so they grow with the page) and the picture is
    // kept at screen resolution (so it stays sharp).
    const box = this.canvas.getBoundingClientRect();
    const zoom = this.canvas.offsetWidth ? box.width / this.canvas.offsetWidth : 1;
    const ratio = Math.min(Math.max(1.5, zoom), (devicePixelRatio || 1) * zoom);
    this.w = this.canvas.offsetWidth;
    this.h = this.canvas.offsetHeight;
    this.canvas.width = Math.round(this.w * ratio);
    this.canvas.height = Math.round(this.h * ratio);
    this.g.setTransform(ratio, 0, 0, ratio, 0, 0);
    const want = Math.min(this.slow ? 60 : 130, Math.round((this.w * this.h) / (this.areaPerFlake * (this.slow ? 2 : 1))));
    while (this.flakes.length < want) this.flakes.push(this.flake(true));
    this.flakes.length = want;
  }

  private flake(anywhere: boolean): Flake {
    const z = Math.random() ** 2;
    return { x: Math.random() * this.w, y: anywhere ? Math.random() * this.h : -12, z, r: 1 + z * 2.6, v: 0.35 + z * 1.15,
      p: Math.random() * 6.3, crystal: z > (this.slow ? 0.8 : 0.62) };
  }

  /** One frame. `dt` is the time since the last frame, in 60-per-second frames. */
  draw(dt: number) {
    const g = this.g;
    if (!g) return;
    g.clearRect(0, 0, this.w, this.h);
    this.wind += (0.25 - this.wind) * 0.018 * dt; // a gust dies down by itself
    g.fillStyle = "#fff";
    g.strokeStyle = "#fff";
    g.lineWidth = 1.3;
    g.lineCap = "round";
    for (const s of this.flakes) {
      s.p += 0.018 * dt;
      s.y += s.v * dt;
      s.x += (Math.sin(s.p) * 0.35 + this.wind * (0.5 + s.z)) * dt;
      if (s.y > this.h + 12) Object.assign(s, this.flake(false));
      if (s.x > this.w + 12) s.x = -12;
      if (s.x < -12) s.x = this.w + 12;
      g.globalAlpha = 0.5 + s.z * 0.5;
      if (s.crystal) this.crystal(s);
      else { g.beginPath(); g.arc(s.x, s.y, s.r, 0, 7); g.fill(); }
    }
    g.globalAlpha = 1;
  }

  private crystal(s: Flake) {
    const g = this.g;
    if (!g) return;
    const R = s.r * 2;
    g.beginPath();
    for (let a = 0; a < 6; a++) {
      const t = (a * Math.PI) / 3 + s.p * 0.4;
      const X = Math.cos(t);
      const Y = Math.sin(t);
      g.moveTo(s.x, s.y);
      g.lineTo(s.x + X * R, s.y + Y * R);
      for (const q of [-0.7, 0.7]) {
        g.moveTo(s.x + X * R * 0.55, s.y + Y * R * 0.55);
        g.lineTo(s.x + X * R * 0.55 + Math.cos(t + q) * R * 0.36, s.y + Y * R * 0.55 + Math.sin(t + q) * R * 0.36);
      }
    }
    g.stroke();
  }
}

// ---------- one loop for every scene on the page ----------
const active = new Set<Snow>();
let frame = 0;
let last = 0;

function tick(time: number) {
  const dt = Math.min(3, (time - last) / 16.7 || 1);
  last = time;
  for (const snow of active) if (snow.visible) snow.draw(dt);
  frame = active.size && !document.hidden ? requestAnimationFrame(tick) : 0;
}

function wake() {
  if (!frame && active.size && !document.hidden && !calm()) { last = performance.now(); frame = requestAnimationFrame(tick); }
}

if (typeof document !== "undefined") {
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && frame) { cancelAnimationFrame(frame); frame = 0; } else wake();
  });
}

/** Start snow on a canvas. Returns the Snow (for a gust) and a function that stops it. */
export function startSnow(canvas: HTMLCanvasElement, areaPerFlake?: number): { snow: Snow; stop: () => void } {
  const snow = new Snow(canvas, areaPerFlake);
  if (!canvas.getContext("2d")) return { snow, stop: () => undefined }; // nothing to draw on: no snow, no observers
  const still = calm();
  if (still) snow.draw(0); // reduced motion: still snow, drawn once
  const resized = new ResizeObserver(() => { snow.size(); if (still) snow.draw(0); });
  resized.observe(canvas);
  const seen = new IntersectionObserver(([entry]) => { snow.visible = entry.isIntersecting; });
  seen.observe(canvas);
  if (!still) { active.add(snow); wake(); }
  return {
    snow,
    stop: () => { active.delete(snow); resized.disconnect(); seen.disconnect(); },
  };
}
