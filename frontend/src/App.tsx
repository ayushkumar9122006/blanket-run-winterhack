import { useEffect, useState } from "react";
import { ApiError, getLoads, getMe, type Load, type Profile } from "./api";
import { accessToken, configured, confirm, friendly, resendCode, signIn, signOut, signUp } from "./auth";

type Screen = "signin" | "signup" | "confirm" | "loads";

const URGENCY: Record<Load["needed_by"], string> = {
  tonight: "Needed tonight",
  this_week: "Needed this week",
  later: "Needed later",
};

function Field(props: { label: string; type?: string; value: string; onChange: (v: string) => void; autoComplete?: string; hint?: string }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      <input
        type={props.type ?? "text"}
        value={props.value}
        autoComplete={props.autoComplete}
        onChange={(e) => props.onChange(e.target.value)}
        required
      />
      {props.hint && <small>{props.hint}</small>}
    </label>
  );
}

function AuthForms({ onSignedIn }: { onSignedIn: () => void }) {
  const [screen, setScreen] = useState<"signin" | "signup" | "confirm">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await work();
    } catch (error) {
      if ((error as { name?: string }).name === "UserNotConfirmedException") setScreen("confirm");
      setMessage(friendly(error));
    } finally {
      setBusy(false);
    }
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (screen === "signup") run(async () => { await signUp(email, password); setScreen("confirm"); setMessage("We sent a code to your email. Enter it below."); });
    else if (screen === "confirm") run(async () => { await confirm(email, code); await signIn(email, password); onSignedIn(); });
    else run(async () => { await signIn(email, password); onSignedIn(); });
  };

  const title = { signin: "Sign in", signup: "Create your account", confirm: "Confirm your email" }[screen];

  return (
    <main>
      <h1>{title}</h1>
      <form onSubmit={submit}>
        <Field label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" />
        {screen !== "confirm" && (
          <Field label="Password" type="password" value={password} onChange={setPassword}
            autoComplete={screen === "signup" ? "new-password" : "current-password"}
            hint={screen === "signup" ? "At least 10 characters, with upper case, lower case and a number." : undefined} />
        )}
        {screen === "confirm" && (
          <>
            <Field label="Code from your email" value={code} onChange={setCode} autoComplete="one-time-code" />
            {!password && <Field label="Password" type="password" value={password} onChange={setPassword} autoComplete="current-password" />}
            <button type="button" className="link" onClick={() => run(async () => { await resendCode(email); setMessage("We sent a new code."); })}>Send a new code</button>
          </>
        )}
        {message && <p role="alert" className="notice">{message}</p>}
        <button className="primary" disabled={busy}>{busy ? "Please wait…" : { signin: "Sign in", signup: "Create account", confirm: "Confirm and sign in" }[screen]}</button>
      </form>
      {screen === "signin" && <button className="link" onClick={() => { setMessage(""); setScreen("signup"); }}>New here? Create an account</button>}
      {screen !== "signin" && <button className="link" onClick={() => { setMessage(""); setScreen("signin"); }}>I already have an account</button>}
    </main>
  );
}

function LoadsScreen({ onSignedOut }: { onSignedOut: () => void }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loads, setLoads] = useState<Load[] | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    let live = true;
    async function refresh() {
      try {
        const me = await getMe();
        const result = me.role === "volunteer" ? await getLoads() : { loads: [] };
        if (live) { setProfile(me); setLoads(result.loads); setProblem(""); }
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) { signOut(); onSignedOut(); return; }
        if (live) setProblem(error instanceof ApiError ? error.message : "We could not reach the server. Check your connection.");
      }
    }
    refresh();
    const timer = setInterval(refresh, 5000); // PLAN.md: screens refresh every 5 seconds, no WebSockets
    return () => { live = false; clearInterval(timer); };
  }, [onSignedOut]);

  return (
    <main>
      <h1>Loads near a need</h1>
      {problem && <p role="alert" className="notice">{problem}</p>}
      {profile && profile.role !== "volunteer" && <p className="notice">This page is for volunteers. Your role is {profile.role}.</p>}
      {loads && loads.length === 0 && profile?.role === "volunteer" && <p>No loads are waiting for a shelter right now. This page updates by itself.</p>}
      <ul className="loads">
        {loads?.map((load) => (
          <li key={load.load_id}>
            <h2>{load.match_qty} {load.item}s, {load.size_label}</h2>
            <p>Pick up at {load.point_name}</p>
            <p>Deliver to {load.shelter_name}, {load.distance_km} km away</p>
            <p><strong>{URGENCY[load.needed_by]}</strong></p>
          </li>
        ))}
      </ul>
      <button className="link" onClick={() => { signOut(); onSignedOut(); }}>Sign out</button>
    </main>
  );
}

export default function App() {
  const [screen, setScreen] = useState<Screen | "start">("start");

  useEffect(() => {
    if (!configured) return;
    accessToken().then((token) => setScreen(token ? "loads" : "signin"));
  }, []);

  return (
    <>
      <header><strong>Blanket Run</strong></header>
      {!configured && <main><p role="alert" className="notice">This site is not connected to the server yet. Set the VITE_ variables from docs/DEPLOY.md and build again.</p></main>}
      {configured && screen === "start" && <main><p>Loading…</p></main>}
      {configured && (screen === "signin" || screen === "signup" || screen === "confirm") && <AuthForms onSignedIn={() => setScreen("loads")} />}
      {configured && screen === "loads" && <LoadsScreen onSignedOut={() => setScreen("signin")} />}
      <footer>Prototype with simulated shelters and volunteers.</footer>
    </>
  );
}
