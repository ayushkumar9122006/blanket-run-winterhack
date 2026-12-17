import { useEffect, useState } from "react";
import { ApiError } from "./api";
import { announce, errorText, setEnglishOnly, t, urgencyName } from "./text";

export const ITEM_SIZES: Record<string, string[]> = { blanket: ["single", "double"], jacket: ["child", "S", "M", "L", "XL"] };
export const URGENCIES = ["tonight", "this_week", "later"] as const;
export const urgencyOptions = (): [string, string][] => URGENCIES.map((u): [string, string] => [u, urgencyName(u)]);
export const AREAS = ["Gandhi Maidan", "Kankarbagh", "Rajendra Nagar", "Boring Road", "Danapur"];

export function problemText(error: unknown): string {
  return error instanceof ApiError ? errorText(error.code, error.message) : t("error.NETWORK");
}

export function Field(props: { label: string; type?: string; value: string; onChange: (v: string) => void; autoComplete?: string; hint?: string; required?: boolean }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      <input type={props.type ?? "text"} value={props.value} autoComplete={props.autoComplete} required={props.required ?? true}
        inputMode={props.type === "number" ? "numeric" : undefined} onChange={(e) => props.onChange(e.target.value)} />
      {props.hint && <small>{props.hint}</small>}
    </label>
  );
}

export function Choice(props: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      <select value={props.value} onChange={(e) => props.onChange(e.target.value)}>
        {props.options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </label>
  );
}

/** A form button that shows the server's words when something goes wrong. Runs one action at a time. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function run(work: () => Promise<unknown>, after?: () => void) {
    setBusy(true);
    setError(null);
    try { await work(); after?.(); } catch (caught) { setError(caught); } finally { setBusy(false); }
  }
  // `error` is the raw error, for screens that react to a particular code (for example ALREADY_CLAIMED)
  return { busy, problem: error ? problemText(error) : "", error, run, clear: () => setError(null) };
}

export function Problem({ text }: { text: string }) {
  return text ? <p role="alert" className="notice">{text}</p> : null;
}

/** One bar split into numbers with words next to it, so meaning never depends on colour alone. */
export function Progress(props: { parts: { label: string; value: number; className: string }[] }) {
  const total = props.parts.reduce((sum, p) => sum + p.value, 0) || 1;
  return (
    <div>
      <div className="bar" aria-hidden="true">
        {props.parts.filter((p) => p.value > 0).map((p) => <span key={p.label} className={p.className} style={{ width: `${(100 * p.value) / total}%` }} />)}
      </div>
      <p className="legend">{props.parts.map((p) => `${p.label} ${p.value}`).join(" · ")}</p>
    </div>
  );
}

/** Admin and keeper screens stay in English. The flag is set before the children draw, so they never flash in Hindi. */
export function EnglishOnly({ children }: { children: React.ReactNode }) {
  setEnglishOnly(true, true); // quiet: no other component may be told while this one is drawing
  useEffect(() => { announce(); return () => setEnglishOnly(false); }, []); // now the header hears about it
  return <>{children}</>;
}

export function SignOut({ onSignedOut }: { onSignedOut: () => void }) {
  return <button className="link" onClick={onSignedOut}>{t("auth.signout")}</button>;
}

/** The current time in milliseconds, updated every second, for countdowns. */
export function useNow(every = 1000): number {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), every); return () => clearInterval(timer); }, [every]);
  return now;
}

/** A button that asks "are you sure?" first, in plain words, before it does something that cannot be undone. */
export function Confirm(props: { label: string; question: string; yes: string; keep: string; busy: boolean; onYes: () => void }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <button onClick={() => setAsking(true)}>{props.label}</button>;
  return (
    <div className="row" role="group" aria-label={props.label}>
      <p>{props.question}</p>
      <button className="danger" disabled={props.busy} onClick={() => { setAsking(false); props.onYes(); }}>{props.yes}</button>
      <button className="link" onClick={() => setAsking(false)}>{props.keep}</button>
    </div>
  );
}
