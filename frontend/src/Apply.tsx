import { useState } from "react";
import { applyForOrg, type Org } from "./api";
import { AREAS, Choice, Field, Problem, useAction } from "./ui";
import { t } from "./text";
import { Go, Scene } from "./Scene";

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
      <Scene houses={[]} label={t("apply.title")} />
      <h1>{t("apply.title")}</h1>
      <p>{t("apply.intro")}</p>
      <form onSubmit={submit}>
        <Choice label={t("apply.weAre")} value={type} onChange={setType} options={[["shelter", t("apply.shelter")], ["collection_point", t("apply.point")]]} />
        <Field label={t("apply.name")} value={name} onChange={setName} hint={t("apply.nameHint")} />
        <Choice label={t("apply.area")} value={area} onChange={setArea} options={AREAS.map((a) => [a, a])} />
        <Problem text={problem} />
        <Go disabled={busy}>{busy ? t("app.wait") : t("apply.send")}</Go>
      </form>
      <button className="link" onClick={onBack}>{t("apply.back")}</button>
    </main>
  );
}
