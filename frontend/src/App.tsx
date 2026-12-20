import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, allowCalls, getMe, setLanguage, type Profile } from "./api";
import { accessToken, configured, confirm, friendly, resendCode, signIn, signOut, signUp } from "./auth";
import { mockMode } from "./mock";
import Admin from "./Admin";
import Apply from "./Apply";
import Keeper from "./Keeper";
import Shelter from "./Shelter";
import Volunteer, { forgetFinishedRun } from "./Volunteer";
import { EnglishOnly, Field, PasswordField, Placeholder, Problem, Welcome, problemText } from "./ui";
import { Go, Scene } from "./Scene";
import { ChooseRole, ChosenHead } from "./ChooseRole";
import { CHOICES, change, linksFor, mismatchKey, type Choice } from "./start";
import { adoptLang, savedChoice, setLang, t, useLang } from "./text";
import { useBackStep } from "./useBack";
import { usePace } from "./usePace";

type AuthScreen = "signin" | "signup" | "confirm";
const WANTS_APPLY = "blanket-run-wants-apply"; // the "We are a shelter or collection point" link, kept across sign-in

function AuthForms({ onSignedIn, first = "signin" }: { onSignedIn: (chosen: Choice | null) => void; first?: AuthScreen }) {
  const [screen, setScreen] = useState<AuthScreen>(first);
  // Stage 7d: "I am a..." is only a screen choice. It stays in this component's memory, nothing is chosen at first,
  // and it is never sent anywhere: the server alone decides the role after sign-in.
  const [choice, setChoice] = useState<Choice | null>(null);
  const [backFromChange, setBackFromChange] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // Ask for the password on the confirm screen only if it is empty when we get there. Deciding this once
  // (not on every key press) keeps the box on screen while the person types.
  const [askPassword, setAskPassword] = useState(first === "confirm");
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const cameFrom = useRef<AuthScreen>("signin"); // the screen the code screen was opened from, for Back
  const goTo = (next: AuthScreen) => {
    if (next === "confirm") cameFrom.current = screen;
    setAskPassword(next === "confirm" && !password);
    setScreen(next);
  };
  // Stage 7h: Back goes one step back inside the app: code screen to where it came from, sign-up to sign-in, step 2 to step 1.
  useBackStep("choice", choice !== null && !LocalSignIn, () => { setMessage(""); setBackFromChange(true); setChoice(change()); });
  useBackStep("signup", screen === "signup" || (screen === "confirm" && cameFrom.current === "signup"), () => { setMessage(""); goTo("signin"); });
  useBackStep("confirm", screen === "confirm", () => { setMessage(""); goTo(cameFrom.current); });

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await work();
    } catch (error) {
      if ((error as { name?: string }).name === "UserNotConfirmedException") goTo("confirm");
      setMessage(friendly(error));
    } finally {
      setBusy(false);
    }
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (screen === "signup") run(async () => { await signUp(email, password); goTo("confirm"); setMessage(t("auth.codeSent")); });
    else if (screen === "confirm") run(async () => { await confirm(email, code); await signIn(email, password); onSignedIn(choice); });
    else run(async () => { await signIn(email, password); onSignedIn(choice); });
  };

  const title = { signin: t("auth.signin"), signup: t("auth.signup"), confirm: t("auth.confirm") }[screen];

  if (LocalSignIn) return <Suspense fallback={<main><Placeholder /></main>}><LocalSignIn onSignedIn={() => onSignedIn(null)} /></Suspense>;

  // Step 1: "I am a...", nothing chosen yet. No form here, so a new visitor sees who the app is for first.
  if (screen === "signin" && !choice) {
    return (
      <main>
        <Welcome short><ChooseRole focusHeading={backFromChange} onChoose={(c) => { setMessage(""); setChoice(c); }} /></Welcome>
      </main>
    );
  }
  const links = choice ? linksFor(choice) : null;
  const chosenTitle = choice ? t(CHOICES.find((c) => c.choice === choice)!.signin) : title;

  return (
    <main>
      {screen === "signin" ? <Welcome compact /> : <Scene houses={[]} label={title} />}
      {screen === "signin"
        ? <ChosenHead title={chosenTitle} onChange={() => { setMessage(""); setBackFromChange(true); setChoice(change()); }} />
        : <h1>{title}</h1>}
      <form onSubmit={submit}>
        <Field label={t("auth.email")} type="email" value={email} onChange={setEmail} autoComplete="email" />
        {(screen !== "confirm" || askPassword) && (
          <PasswordField key={screen} label={t("auth.password")} value={password} onChange={setPassword}
            autoComplete={screen === "signup" ? "new-password" : "current-password"}
            hint={screen === "signup" ? t("auth.passwordHint") : undefined} />
        )}
        {screen === "confirm" && (
          <>
            <Field label={t("auth.code")} value={code} onChange={setCode} autoComplete="one-time-code" />
            <button type="button" className="link" onClick={() => run(async () => { await resendCode(email); setMessage(t("auth.newCodeSent")); })}>{t("auth.newCode")}</button>
          </>
        )}
        <Problem text={message} />
        <Go disabled={busy}>{busy ? t("app.wait") : { signin: t("auth.signin"), signup: t("auth.createButton"), confirm: t("auth.confirmButton") }[screen]}</Go>
      </form>
      {screen === "signin" && links?.signUp && <button className="link" onClick={() => { setMessage(""); goTo("signup"); }}>{t("auth.newHere")}</button>}
      {screen !== "signin" && <button className="link" onClick={() => { setMessage(""); goTo("signin"); }}>{t("auth.haveAccount")}</button>}
      {/* The application link keeps its existing flag in sessionStorage. It says "open the form after sign-up", never a role. */}
      {screen === "signin" && links?.applyForm && <button className="link" onClick={() => { sessionStorage.setItem(WANTS_APPLY, "1"); goTo("signup"); }}>{t("auth.weAreOrg")}</button>}
      {screen === "signin" && links?.adminNote && <p className="caption">{t("start.adminNote")}</p>}
    </main>
  );
}

// The demo-user picker exists only in the local build. In the production build this is null and the file is not shipped.
const LocalSignIn = import.meta.env.MODE === "localdev" ? lazy(() => import("./LocalSignIn")) : null;

function Session({ onSignedOut, chosen }: { onSignedOut: () => void; chosen: Choice | null }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [noteOpen, setNoteOpen] = useState(true); // the "we opened the other screen" line, in memory only
  const [problem, setProblem] = useState("");
  const [applying, setApplying] = useState(false);
  const firstLoad = useRef(true);
  const leave = useCallback(() => { forgetFinishedRun(); signOut(); onSignedOut(); }, [onSignedOut]);

  const refresh = useCallback(async () => {
    try {
      const me = await getMe();
      setProfile(me);
      setProblem("");
      if (firstLoad.current) { // the person's latest pick in this browser wins and is saved; otherwise the profile decides
        firstLoad.current = false;
        const picked = savedChoice();
        if (picked && picked !== me.language) setLanguage(picked).catch(() => undefined);
        else adoptLang(me.language === "hi" ? "hi" : "en");
      }
      if (sessionStorage.getItem(WANTS_APPLY) && me.role === "volunteer" && !me.org) { setApplying(true); setNoteOpen(false); } // the form is what they asked for
      sessionStorage.removeItem(WANTS_APPLY);
      return true;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) { leave(); return false; }
      setProblem(problemText(error));
      return false;
    }
  }, [leave]);
  useEffect(() => { allowCalls(); }, []); // before usePace below makes its first call
  usePace(refresh); // every 2 s, see pace.ts

  // A page's background refresh was refused (403). Read the profile again now: if the role or place changed (an admin
  // approved this volunteer as a shelter), the page for the new role takes over and no error is shown.
  const shown = useRef("");
  shown.current = profile ? `${profile.role}|${profile.org?.org_id ?? ""}|${profile.org?.status ?? ""}` : "";
  const roleChanged = useCallback(async () => {
    const me = await getMe();
    const changed = `${me.role}|${me.org?.org_id ?? ""}|${me.org?.status ?? ""}` !== shown.current;
    setProfile(me);
    return changed;
  }, []);

  useBackStep("apply", !!profile && applying && profile.role === "volunteer" && !profile.org, () => setApplying(false)); // the form opens over the main screen
  if (!profile) return <main><Problem text={problem} />{!problem && <Placeholder />}{problem && <button className="link" onClick={leave}>{t("auth.signout")}</button>}</main>;
  if (applying && profile.role === "volunteer" && !profile.org) {
    return <Apply onDone={() => { setApplying(false); refresh(); }} onBack={() => setApplying(false)} />;
  }
  const name = profile.org?.name ?? t("shel.ourPlace");
  // The server's role decides the screen. If the person picked another card, say so once and calmly.
  const noteKey = noteOpen ? mismatchKey(chosen, profile.role) : null;
  const note = noteKey && (
    <div className="start-note">
      <p role="status" className="notice">{t(noteKey)} <button type="button" className="link small" onClick={() => setNoteOpen(false)}>{t("start.ok")}</button></p>
    </div>
  );
  if (profile.role === "admin") return <>{note}<EnglishOnly><Admin onSignedOut={leave} /></EnglishOnly></>;
  if (profile.role === "shelter") return <>{note}<Shelter name={name} onSignedOut={leave} roleChanged={roleChanged} /></>;
  if (profile.role === "keeper") return <>{note}<EnglishOnly><Keeper name={name} onSignedOut={leave} roleChanged={roleChanged} /></EnglishOnly></>;
  return <>{note}<Volunteer profile={profile} onApply={() => setApplying(true)} onSignedOut={leave} roleChanged={roleChanged} /></>;
}

/** A small folded blanket: three stripes on a rounded square. Decorative, so the screen reader skips it. */
function Logo() {
  return (
    <svg className="logo" viewBox="0 0 32 32" width="28" height="28" aria-hidden="true" focusable="false">
      <rect x="1" y="1" width="30" height="30" rx="8" fill="#f5f9ff" />
      <path d="M5 11h22M5 16h22M5 21h22" stroke="#0d2152" strokeWidth="3" strokeLinecap="round" />
      <path d="M22 5v22" stroke="#ffc243" strokeWidth="3.5" strokeLinecap="round" />
    </svg>
  );
}

/** Show the new language at once and, once signed in, keep it in the profile so the next phone uses it too. */
function switchLanguage(next: "en" | "hi", signedIn: boolean) {
  setLang(next);
  if (signedIn) setLanguage(next).catch(() => undefined); // the choice still works on this phone if saving fails
}

export default function App() {
  const [screen, setScreen] = useState<AuthScreen | "start" | "session">("start");
  const [chosen, setChosen] = useState<Choice | null>(null); // the start-page choice, kept in memory until the first screen is open
  const { lang, englishOnly } = useLang(); // draws the whole page again when the language changes

  useEffect(() => {
    if (mockMode) { setScreen(mockMode === "confirm" ? "confirm" : "session"); return; }
    if (!configured) return;
    accessToken().then((token) => setScreen(token ? "session" : "signin"));
  }, []);

  const ready = configured || mockMode;
  return (
    <>
      <header>
        <span className="brand"><Logo /><strong lang="en">{t("app.name")}</strong></span>
        {!englishOnly && (
          <button className="lang" lang={lang === "hi" ? "en" : "hi"} aria-label={t("lang.switchLabel")} onClick={() => switchLanguage(lang === "hi" ? "en" : "hi", screen === "session")}>
            {t("lang.switchTo")}
          </button>
        )}
      </header>
      {!ready && <main><p role="alert" className="notice">{t("app.notConnected")}</p></main>}
      {ready && screen === "start" && <main><Placeholder /></main>}
      {ready && screen !== "start" && screen !== "session" && <AuthForms first={screen} onSignedIn={(c) => { setChosen(c); setScreen("session"); }} />}
      {ready && screen === "session" && <Session chosen={chosen} onSignedOut={() => { setChosen(null); setScreen("signin"); }} />}
      <footer>{t("app.footer")}</footer>
    </>
  );
}
