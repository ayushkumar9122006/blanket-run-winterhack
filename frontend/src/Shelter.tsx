import { useCallback, useEffect, useState } from "react";
import { changeRequest, createRequest, getRequests, type Request } from "./api";
import { Choice, Field, ITEM_SIZES, Placeholder, Problem, AskAdminToDelete, SignOut, problemText, urgencyOptions, useAction } from "./ui";
import { useBackStep } from "./useBack";
import { requestHouse, totalsByKind } from "./town";
import { Go, Key, Scene } from "./Scene";
import { itemName, itemTitle, requestStatus, sizeName, t, urgencyName } from "./text";
import { backgroundRefresh } from "./refresh";

function NewRequest({ onDone }: { onDone: () => void }) {
  const [item, setItem] = useState("blanket");
  const [size, setSize] = useState("any");
  const [urgency, setUrgency] = useState("tonight");
  const [needed, setNeeded] = useState("");
  const { busy, problem, run } = useAction();
  const sizes: [string, string][] = [["any", t("size.Any")], ...ITEM_SIZES[item].map((s): [string, string] => [s, sizeName(s)])];

  return (
    <form onSubmit={(e) => { e.preventDefault(); run(() => createRequest(item, size, urgency, Number(needed)), () => { setNeeded(""); onDone(); }); }}>
      <Choice label={t("shel.whatNeed")} value={item} onChange={(v) => { setItem(v); setSize("any"); }} options={[["blanket", itemTitle("blanket")], ["jacket", itemTitle("jacket")]]} />
      <Choice label={t("shel.size")} value={size} onChange={setSize} options={sizes} />
      <Choice label={t("shel.howSoon")} value={urgency} onChange={setUrgency} options={urgencyOptions()} />
      <Field label={t("shel.howMany")} type="number" value={needed} onChange={setNeeded} hint={t("shel.howManyHint")} />
      <Problem text={problem} />
      <Go disabled={busy}>{busy ? t("app.wait") : t("shel.ask")}</Go>
    </form>
  );
}

function RequestCard({ request, onChanged }: { request: Request; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [needed, setNeeded] = useState(String(request.needed));
  const [sure, setSure] = useState(false);
  const { busy, problem, run } = useAction();
  const live = request.status !== "CANCELLED" && request.status !== "MET";
  useBackStep(`edit:${request.request_id}`, editing, () => setEditing(false));
  useBackStep(`cancel:${request.request_id}`, sure && live, () => setSure(false));
  const size = sizeName(request.size_label);

  return (
    <li>
      <div className="load-top">
        <h2><span className="big">{request.needed}</span> {itemName(request.item)}, {size}</h2>
        <span className={`urgency u-${request.urgency}`}>{urgencyName(request.urgency)}</span>
      </div>
      <p><strong>{requestStatus(request.status)}</strong></p>
      <Key parts={totalsByKind([requestHouse(request.request_id, "", request)])} />
      <Problem text={problem} />
      {live && !editing && (
        <div className="row">
          <button onClick={() => setEditing(true)}>{t("shel.change")}</button>
          {!sure && <button onClick={() => setSure(true)}>{t("shel.cancel")}</button>}
          {sure && <Go tone="berry" disabled={busy} onClick={() => run(() => changeRequest(request.request_id, { cancel: true }), onChanged)}>{t("shel.cancelYes")}</Go>}
        </div>
      )}
      {editing && (
        <form onSubmit={(e) => { e.preventDefault(); run(() => changeRequest(request.request_id, { needed: Number(needed) }), () => { setEditing(false); onChanged(); }); }}>
          <Field label={t("shel.newNumber")} type="number" value={needed} onChange={setNeeded}
            hint={t("shel.newNumberHint", { min: Math.max(1, request.delivered) })} />
          <Go disabled={busy}>{t("shel.save")}</Go>
          <button type="button" className="link" onClick={() => setEditing(false)}>{t("shel.keep", { n: request.needed })}</button>
        </form>
      )}
    </li>
  );
}

export default function Shelter({ name, onSignedOut, roleChanged }: { name: string; onSignedOut: () => void; roleChanged: () => Promise<boolean> }) {
  const [requests, setRequests] = useState<Request[] | null>(null);
  const [problem, setProblem] = useState("");
  const [adding, setAdding] = useState(false);
  useBackStep("new-request", adding, () => setAdding(false));

  const refresh = useCallback(() => backgroundRefresh(async () => { setRequests((await getRequests()).requests); setProblem(""); },
    roleChanged, (error) => setProblem(problemText(error))), [roleChanged]);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 5000); return () => clearInterval(timer); }, [refresh]);

  // Only the first live request gets the snowy scene. Every request, that one too, is a plain card below.
  const top = requests?.find((r) => r.status !== "CANCELLED" && r.status !== "MET") ?? requests?.[0];
  return (
    <main>
      {requests && (top
        ? <Scene label={t("shel.title", { name })} unit={itemName(top.item)} houses={[requestHouse(top.request_id, name, top)]}
            sky={top.open > 0 ? { big: top.open, words: t("sky.stillNeeded") } : { big: top.delivered, words: t("sky.delivered") }} />
        : <Scene houses={[]} label={t("shel.title", { name })} />)}
      <h1>{t("shel.title", { name })}</h1>
      <Problem text={problem} />
      {!adding && <Go onClick={() => setAdding(true)}>{t("shel.new")}</Go>}
      {adding && <><h2>{t("shel.new")}</h2><NewRequest onDone={() => { setAdding(false); refresh(); }} /><button className="link" onClick={() => setAdding(false)}>{t("shel.back")}</button></>}
      {!requests && !problem && <Placeholder />}
      {requests && requests.length === 0 && !adding && <p>{t("shel.none")}</p>}
      <ul className="cards">{requests?.map((r) => <RequestCard key={r.request_id} request={r} onChanged={refresh} />)}</ul>
      <SignOut onSignedOut={onSignedOut} />
      <AskAdminToDelete />
    </main>
  );
}
