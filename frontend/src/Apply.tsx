import { useState } from "react";
import { applyForOrg, type Org } from "./api";
import { AREAS, Choice, Field, Problem, useAction } from "./ui";

/** "We are a shelter or collection point". The role changes only after an admin approves. */
export default function Apply({ onDone, onBack }: { onDone: (org: Org) => void; onBack: () => void }) {
  const [type, setType] = useState("shelter");
  const [name, setName] = useState("");
  const [area, setArea] = useState(AREAS[0]);
  const { busy, problem, run } = useAction();

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => onDone(await applyForOrg(type, name.trim(), area)));
  };

  return (
    <main>
      <h1>We are a shelter or collection point</h1>
      <p>Tell us who you are. An admin checks your answer, then your account can ask for or store blankets. Until then you can still carry loads as a volunteer.</p>
      <form onSubmit={submit}>
        <Choice label="We are a" value={type} onChange={setType} options={[["shelter", "Shelter (we need blankets)"], ["collection_point", "Collection point (we store blankets)"]]} />
        <Field label="Name of your place" value={name} onChange={setName} hint="2 to 80 letters or digits." />
        <Choice label="Area" value={area} onChange={setArea} options={AREAS.map((a) => [a, a])} />
        <Problem text={problem} />
        <button className="primary" disabled={busy}>{busy ? "Please wait…" : "Send application"}</button>
      </form>
      <button className="link" onClick={onBack}>Back</button>
    </main>
  );
}
