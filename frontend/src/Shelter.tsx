import { useCallback, useEffect, useState } from "react";
import { changeRequest, createRequest, getRequests, type Request } from "./api";
import { Choice, Field, ITEM_SIZES, Problem, Progress, SignOut, URGENCY_LABEL, problemText, useAction } from "./ui";

const STATUS_WORDS: Record<Request["status"], string> = {
  OPEN: "Waiting for a volunteer", PARTLY_COVERED: "Partly covered", COVERED: "Covered, on the way", MET: "All delivered", CANCELLED: "Cancelled",
};

function NewRequest({ onDone }: { onDone: () => void }) {
  const [item, setItem] = useState("blanket");
  const [size, setSize] = useState("any");
  const [urgency, setUrgency] = useState("tonight");
  const [needed, setNeeded] = useState("");
  const { busy, problem, run } = useAction();
  const sizes: [string, string][] = [["any", "Any size"], ...ITEM_SIZES[item].map((s): [string, string] => [s, s])];

  return (
    <form onSubmit={(e) => { e.preventDefault(); run(() => createRequest(item, size, urgency, Number(needed)), () => { setNeeded(""); onDone(); }); }}>
      <Choice label="What do you need?" value={item} onChange={(v) => { setItem(v); setSize("any"); }} options={[["blanket", "Blankets"], ["jacket", "Jackets"]]} />
      <Choice label="Size" value={size} onChange={setSize} options={sizes} />
      <Choice label="How soon?" value={urgency} onChange={setUrgency} options={Object.entries(URGENCY_LABEL)} />
      <Field label="How many?" type="number" value={needed} onChange={setNeeded} hint="A whole number from 1 to 500." />
      <Problem text={problem} />
      <button className="primary" disabled={busy}>{busy ? "Please wait…" : "Ask for these items"}</button>
    </form>
  );
}

function RequestCard({ request, onChanged }: { request: Request; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [needed, setNeeded] = useState(String(request.needed));
  const [sure, setSure] = useState(false);
  const { busy, problem, run } = useAction();
  const live = request.status !== "CANCELLED" && request.status !== "MET";
  const size = request.size_label === "any" ? "any size" : request.size_label;

  return (
    <li>
      <h2>{request.needed} {request.item}s, {size}</h2>
      <p><strong>{STATUS_WORDS[request.status]}</strong> · {URGENCY_LABEL[request.urgency]}</p>
      <Progress parts={[
        { label: "Delivered", value: request.delivered, className: "done" },
        { label: "On the way", value: request.reserved, className: "moving" },
        { label: "Still needed", value: request.open, className: "open" },
      ]} />
      <Problem text={problem} />
      {live && !editing && (
        <div className="row">
          <button onClick={() => setEditing(true)}>Change the number</button>
          {!sure && <button onClick={() => setSure(true)}>Cancel request</button>}
          {sure && <button className="danger" disabled={busy} onClick={() => run(() => changeRequest(request.request_id, { cancel: true }), onChanged)}>Yes, cancel it</button>}
        </div>
      )}
      {editing && (
        <form onSubmit={(e) => { e.preventDefault(); run(() => changeRequest(request.request_id, { needed: Number(needed) }), () => { setEditing(false); onChanged(); }); }}>
          <Field label="New number needed" type="number" value={needed} onChange={setNeeded}
            hint={`At least ${Math.max(1, request.delivered)}. Use Cancel request for none.`} />
          <button className="primary" disabled={busy}>Save</button>
          <button type="button" className="link" onClick={() => setEditing(false)}>Keep {request.needed}</button>
        </form>
      )}
    </li>
  );
}

export default function Shelter({ name, onSignedOut }: { name: string; onSignedOut: () => void }) {
  const [requests, setRequests] = useState<Request[] | null>(null);
  const [problem, setProblem] = useState("");
  const [adding, setAdding] = useState(false);

  const refresh = useCallback(async () => {
    try { setRequests((await getRequests()).requests); setProblem(""); } catch (error) { setProblem(problemText(error)); }
  }, []);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 5000); return () => clearInterval(timer); }, [refresh]);

  return (
    <main>
      <h1>{name}: our requests</h1>
      <Problem text={problem} />
      {!adding && <button className="primary" onClick={() => setAdding(true)}>New request</button>}
      {adding && <><h2>New request</h2><NewRequest onDone={() => { setAdding(false); refresh(); }} /><button className="link" onClick={() => setAdding(false)}>Back to my requests</button></>}
      {requests && requests.length === 0 && !adding && <p>You have not asked for anything yet.</p>}
      <ul className="cards">{requests?.map((r) => <RequestCard key={r.request_id} request={r} onChanged={refresh} />)}</ul>
      <SignOut onSignedOut={onSignedOut} />
    </main>
  );
}
