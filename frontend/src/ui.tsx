import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { oneAtATime } from "./town";
import { HIDDEN, passwordView } from "./password";
import { Go, Scene } from "./Scene";
import { ApiError, deleteMe } from "./api";
import { announce, errorText, setEnglishOnly, t, urgencyName } from "./text";
import { useBackStep } from "./useBack";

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

/** A password box with a show-password button inside it. The password goes back to hidden when the screen changes
 *  (this box is drawn again), when the page is left, or when the tab is hidden. The password is never logged or kept. */
export function PasswordField(props: { label: string; value: string; onChange: (v: string) => void; autoComplete: string; hint?: string }) {
  const id = useId();
  const [shown, setShown] = useState(HIDDEN);
  useEffect(() => {
    const hide = () => setShown(HIDDEN);
    const onVisibility = () => { if (document.hidden) hide(); };
    window.addEventListener("pagehide", hide);
    document.addEventListener("visibilitychange", onVisibility);
    return () => { window.removeEventListener("pagehide", hide); document.removeEventListener("visibilitychange", onVisibility); };
  }, []);
  const view = passwordView(shown);
  return (
    <div className="field">
      <label htmlFor={id}>{props.label}</label>
      <div className="pw">
        <input id={id} type={view.type} value={props.value} autoComplete={props.autoComplete} required
          autoCapitalize="none" autoCorrect="off" spellCheck={false} onChange={(e) => props.onChange(e.target.value)} />
        <button type="button" className="eye" aria-pressed={view.pressed} aria-label={t(view.labelKey)} aria-controls={id}
          title={t(view.labelKey)} onClick={() => setShown((s) => !s)}>
          <Eye open={!view.pressed} />
        </button>
      </div>
      {props.hint && <small>{props.hint}</small>}
    </div>
  );
}

/** An eye (press to show) or a crossed-out eye (press to hide). Decorative: the button's label says it in words. */
function Eye({ open }: { open: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
      <circle cx="12" cy="12" r="3" />
      {!open && <path d="M4 4l16 16" />}
    </svg>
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
  const once = useRef(oneAtATime()); // a double tap sends one request, even before the button shows "Please wait"
  async function run(work: () => Promise<unknown>, after?: () => void) {
    await once.current(async () => {
      setBusy(true);
      setError(null);
      try { await work(); after?.(); } catch (caught) { setError(caught); } finally { setBusy(false); }
    });
  }
  // `error` is the raw error, for screens that react to a particular code (for example ALREADY_CLAIMED)
  return { busy, problem: error ? problemText(error) : "", error, run, clear: () => setError(null) };
}

export function Problem({ text }: { text: string }) {
  return text ? <p role="alert" className="notice">{text}</p> : null;
}

/** Sign-in: what the app does, under a tall snowy scene where 8 + 12 delivered blankets light two houses.
 *  Shared by the Cognito and the local sign-in. */
/** `compact` hides the two paragraphs, `short` uses the shorter scene (the sign-in steps, so the buttons come up the page). */
export function Welcome({ children, compact = false, short = compact }: { children?: ReactNode; compact?: boolean; short?: boolean }) {
  return (
    <div className={short ? "short-welcome welcome-wrap" : "welcome-wrap"}>
      <Scene tall={!short} example label={t("welcome.example")} sky={{ title: t("welcome.sky") }} ride={{ at: 40, bundles: 3 }} houses={[
        { key: "a", name: t("welcome.houseA"), type: "shelter", parts: [{ kind: "done", count: 8 }] },
        { key: "b", name: t("welcome.houseB"), type: "shelter", parts: [{ kind: "done", count: 12 }] },
      ]} />
      <section className="welcome" aria-labelledby="welcome-title">
        <h1 id="welcome-title">{t("welcome.title")}</h1>
        {children}
        {!compact && <p>{t("welcome.text")}</p>}
        {!compact && <p className="caption">{t("welcome.example")}</p>}
      </section>
    </div>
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
  useBackStep(`confirm:${useId()}`, asking, () => setAsking(false)); // Back closes the question and shows the button again
  if (!asking) return <button onClick={() => setAsking(true)}>{props.label}</button>;
  return (
    <div className="row" role="group" aria-label={props.label}>
      <p>{props.question}</p>
      <Go tone="berry" disabled={props.busy} onClick={() => { setAsking(false); props.onYes(); }}>{props.yes}</Go>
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
