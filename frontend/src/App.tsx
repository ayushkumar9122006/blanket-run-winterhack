import { useCallback, useEffect, useState } from "react";
import { ApiError, getLoads, getMe, type Load, type Profile } from "./api";
import { accessToken, configured, confirm, friendly, resendCode, signIn, signOut, signUp } from "./auth";
import { mockMode } from "./mock";
import Admin from "./Admin";
import Apply from "./Apply";
import Keeper from "./Keeper";
import Shelter from "./Shelter";
import { Field, Problem, URGENCY_LABEL, problemText } from "./ui";

type AuthScreen = "signin" | "signup" | "confirm";
const WANTS_APPLY = "blanket-run-wants-apply"; // the "We are a shelter or collection point" link, kept across sign-in

function AuthForms({ onSignedIn, first = "signin" }: { onSignedIn: () => void; first?: AuthScreen }) {
  const [screen, setScreen] = useState<AuthScreen>(first);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // Ask for the password on the confirm screen only if it is empty when we get there. Deciding this once
  // (not on every key press) keeps the box on screen while the person types.
  const [askPassword, setAskPassword] = useState(first === "confirm");
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const goTo = (next: AuthScreen) => { setAskPassword(next === "confirm" && !password); setScreen(next); };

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
    if (screen === "signup") run(async () => { await signUp(email, password); goTo("confirm"); setMessage("We sent a code to your email. Enter it below."); });
    else if (screen === "confirm") run(async () => { await confirm(email, code); await signIn(email, password); onSignedIn(); });
    else run(async () => { await signIn(email, password); onSignedIn(); });
  };

  const title = { signin: "Sign in", signup: "Create your account", confirm: "Confirm your email" }[screen];

  return (
    <main>
      <h1>{title}</h1>
      <form onSubmit={submit}>
        <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" />
        {(screen !== "confirm" || askPassword) && (
          <Field label="Password" type="password" value={password} onChange={setPassword}
            autoComplete={screen === "signup" ? "new-password" : "current-password"}
            hint={screen === "signup" ? "At least 10 characters, with upper case, lower case and a number." : undefined} />
        )}
        {screen === "confirm" && (
          <>
            <Field label="Code from your email" value={code} onChange={setCode} autoComplete="one-time-code" />
            <button type="button" className="link" onClick={() => run(async () => { await resendCode(email); setMessage("We sent a new code."); })}>Send a new code</button>
          </>
        )}
        <Problem text={message} />
        <button className="primary" disabled={busy}>{busy ? "Please wait…" : { signin: "Sign in", signup: "Create account", confirm: "Confirm and sign in" }[screen]}</button>
      </form>
      {screen === "signin" && <button className="link" onClick={() => { setMessage(""); goTo("signup"); }}>New here? Create an account</button>}
      {screen !== "signin" && <button className="link" onClick={() => { setMessage(""); goTo("signin"); }}>I already have an account</button>}
      <button className="link" onClick={() => { sessionStorage.setItem(WANTS_APPLY, "1"); goTo("signup"); }}>We are a shelter or collection point</button>
    </main>
  );
}

function VolunteerHome({ profile, onApply, onSignedOut }: { profile: Profile; onApply: () => void; onSignedOut: () => void }) {
  const [loads, setLoads] = useState<Load[] | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    let live = true;
    const refresh = async () => {
      try { const result = await getLoads(); if (live) { setLoads(result.loads); setProblem(""); } }
      catch (error) { if (live) setProblem(problemText(error)); }
    };
    refresh();
    const timer = setInterval(refresh, 5000); // PLAN.md: screens refresh every 5 seconds, no WebSockets
    return () => { live = false; clearInterval(timer); };
  }, []);

  const org = profile.org;
  return (
    <main>
      <h1>Loads near a need</h1>
      {org?.status === "PENDING" && <p className="notice">Your application for {org.name} is waiting for an admin. You can carry loads as a volunteer in the meantime.</p>}
      {org?.status === "REJECTED" && <p className="notice">Your application for {org.name} was not approved. Contact the admin if this is a mistake.</p>}
      <Problem text={problem} />
      {loads && loads.length === 0 && <p>No loads are waiting for a shelter right now. This page updates by itself.</p>}
      <ul className="cards">
        {loads?.map((load) => (
          <li key={load.load_id}>
            <h2>{load.match_qty} {load.item}s, {load.size_label}</h2>
            <p>Pick up at {load.point_name}</p>
            <p>Deliver to {load.shelter_name}, {load.distance_km} km away</p>
            <p><strong>{URGENCY_LABEL[load.needed_by]}</strong></p>
          </li>
        ))}
      </ul>
      {!org && <button className="link" onClick={onApply}>We are a shelter or collection point</button>}
      <button className="link" onClick={onSignedOut}>Sign out</button>
    </main>
  );
}

function Session({ onSignedOut }: { onSignedOut: () => void }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [problem, setProblem] = useState("");
  const [applying, setApplying] = useState(false);
  const leave = useCallback(() => { signOut(); onSignedOut(); }, [onSignedOut]);

  const refresh = useCallback(async () => {
    try {
      const me = await getMe();
      setProfile(me);
      setProblem("");
      if (sessionStorage.getItem(WANTS_APPLY) && me.role === "volunteer" && !me.org) setApplying(true);
      sessionStorage.removeItem(WANTS_APPLY);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) { leave(); return; }
      setProblem(problemText(error));
    }
  }, [leave]);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 5000); return () => clearInterval(timer); }, [refresh]);

  if (!profile) return <main><Problem text={problem} />{!problem && <p>Loading…</p>}{problem && <button className="link" onClick={leave}>Sign out</button>}</main>;
  if (applying && profile.role === "volunteer" && !profile.org) {
    return <Apply onDone={() => { setApplying(false); refresh(); }} onBack={() => setApplying(false)} />;
  }
  const name = profile.org?.name ?? "Our place";
  if (profile.role === "admin") return <Admin onSignedOut={leave} />;
  if (profile.role === "shelter") return <Shelter name={name} onSignedOut={leave} />;
  if (profile.role === "keeper") return <Keeper name={name} onSignedOut={leave} />;
  return <VolunteerHome profile={profile} onApply={() => setApplying(true)} onSignedOut={leave} />;
}

export default function App() {
  const [screen, setScreen] = useState<AuthScreen | "start" | "session">("start");

  useEffect(() => {
    if (mockMode) { setScreen(mockMode === "confirm" ? "confirm" : "session"); return; }
    if (!configured) return;
    accessToken().then((token) => setScreen(token ? "session" : "signin"));
  }, []);

  const ready = configured || mockMode;
  return (
    <>
      <header><strong>Blanket Run</strong></header>
      {!ready && <main><p role="alert" className="notice">This site is not connected to the server yet. Set the VITE_ variables from docs/DEPLOY.md and build again.</p></main>}
      {ready && screen === "start" && <main><p>Loading…</p></main>}
      {ready && screen !== "start" && screen !== "session" && <AuthForms first={screen} onSignedIn={() => setScreen("session")} />}
      {ready && screen === "session" && <Session onSignedOut={() => setScreen("signin")} />}
      <footer>Prototype with simulated shelters and volunteers.</footer>
    </>
  );
}
