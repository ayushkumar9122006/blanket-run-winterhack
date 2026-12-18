// Local build only (see App.tsx): pick a demo user from a list. The server side is scripts/local.py.
// The marker below is checked by backend/tests/test_local_mode.py: it must never appear in the production build.
import { useEffect, useState } from "react";
import { localSignIn } from "./auth";
import { Placeholder, Welcome } from "./ui";
import { Go } from "./Scene";

type Person = { key: string; name: string; role: string };

export default function LocalSignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    fetch("/__local/users").then((r) => r.json()).then((d) => setPeople(d.users))
      .catch(() => setProblem("Cannot reach the local server. Is scripts/local.py still running?"));
  }, []);

  return (
    <main data-marker="blanket-local-signin">
      <Welcome />
      <h2>Pick a demo user</h2>
      <p className="notice">Local demo only. These people are invented, and there are no passwords.</p>
      {problem && <p role="alert" className="notice">{problem}</p>}
      {!people && !problem && <Placeholder />}
      <ul className="cards people">
        {people?.map((p) => (
          <li key={p.key}>
            <Go onClick={() => { localSignIn(p.key); onSignedIn(); }}>{p.name} ({p.role})</Go>
          </li>
        ))}
      </ul>
    </main>
  );
}
