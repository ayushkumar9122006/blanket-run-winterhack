import { useEffect, useRef, useState } from "react";
import { rememberBands, type Band, type BandMemory } from "./strip";
import { ApiError, deleteMe } from "./api";
import { announce, errorText, setEnglishOnly, t, urgencyName } from "./text";

export const ITEM_SIZES: Record<string, string[]> = { blanket: ["single", "double"], jacket: ["child", "S", "M", "L", "XL"] };
export const URGENCIES = ["tonight", "this_week", "later"] as const;
export const urgencyOptions = (): [string, string][] => URGENCIES.map((u): [string, string] => [u, urgencyName(u)]);
export const AREAS = ["Gandhi Maidan", "Kankarbagh", "Rajendra Nagar", "Boring Road", "Danapur"];

export function problemText(error: unknown): string {
  if (error instanceof ApiError && error.code === "STOPPED") return ""; // the account is being deleted: say nothing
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

/** The blanket strip: one woven band per part, each with its own colour, pattern and number. Parts that are 0 are
 *  left out. A band too narrow for its number hides it (CSS container query); the legend always has every number,
 *  in words, so meaning never depends on colour alone. Animations: see rememberBands in strip.ts. */
export function Strip({ bands, label = t("ledger.label") }: { bands: Band[]; label?: string }) {
  const memory = useRef<BandMemory | null>(null);
  memory.current = rememberBands(memory.current, bands);
  const { entered, filled } = memory.current;
  if (bands.length === 0) return null;
  return (
    <figure className="strip-wrap" aria-label={label}>
      <div className="strip" aria-hidden="true">
        {bands.map((b) => (
          <span key={b.key} className={`band k-${b.kind}${entered.has(b.key) ? " enter" : ""}${filled.has(b.key) ? " fill" : ""}`} style={{ flexGrow: b.value }}>
            <b>{b.value}</b>
          </span>
        ))}
      </div>
      <ul className="legend">
        {bands.map((b) => <li key={b.key}><i className={`swatch k-${b.kind}`} aria-hidden="true" /><strong>{b.value}</strong> {b.label}</li>)}
      </ul>
    </figure>
  );
}

/** Sign-in: what the app does in one sentence, and an example strip. Shared by the Cognito and the local sign-in. */
export function Welcome() {
  const example: Band[] = [
    { key: "a", kind: "done", value: 8, label: `Lantern House: ${t("ledger.delivered")}` },
    { key: "b", kind: "moving", value: 12, label: `Asha Night Shelter: ${t("ledger.onTheWay")}` },
  ];
  return (
    <section className="welcome" aria-labelledby="welcome-title">
      <h1 id="welcome-title">{t("welcome.title")}</h1>
      <p>{t("welcome.text")}</p>
      <div className="sample">
        <Strip bands={example} label={t("welcome.example")} />
        <p className="caption">{t("welcome.example")}</p>
      </div>
    </section>
  );
}

/** Grey cards while the first answer is on its way. They have the size of a real card, so nothing jumps. */
export function Placeholder({ cards = 2 }: { cards?: number }) {
  return (
    <div className="placeholders" role="status">
      <span className="sr-only">{t("app.loading")}</span>
      {Array.from({ length: cards }, (_, i) => <div key={i} className="placeholder" aria-hidden="true"><span /><span /><span /></div>)}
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

/** Volunteers delete their own account here, after a plain "are you sure?". On success the page signs out at once,
 *  which also ends every 5-second refresh. Shelters and keepers are told to ask the admin. */
export function DeleteAccount({ onDeleted }: { onDeleted: () => void }) {
  const action = useAction();
  return (
    <section className="account" aria-label={t("acct.delete")}>
      <Confirm label={t("acct.delete")} question={t("acct.deleteQuestion")} yes={t("acct.deleteYes")} keep={t("acct.keep")}
        busy={action.busy} onYes={() => action.run(deleteMe, onDeleted)} />
      <Problem text={action.problem} />
    </section>
  );
}

export function AskAdminToDelete() {
  return <p className="hint">{t("acct.askAdmin")}</p>;
}
