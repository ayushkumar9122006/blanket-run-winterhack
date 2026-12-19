import { useCallback, useEffect, useState } from "react";
import { addStock, confirmReturn, getMyLoads, getStock, makeLoad, type KeeperLoad, type StockRow } from "./api";
import { Choice, Field, ITEM_SIZES, Placeholder, Problem, AskAdminToDelete, SignOut, problemText, useAction } from "./ui";
import { useBackStep } from "./useBack";
import { LoadLedger } from "./Volunteer";
import { loadHouse } from "./town";
import { Go, Scene } from "./Scene";
import { backgroundRefresh } from "./refresh";

const LOAD_WORDS: Record<KeeperLoad["status"], string> = {
  AVAILABLE: "On the shelf", CLAIMED: "Claimed by a volunteer", IN_TRANSIT: "On the road", CLOSED: "Finished",
};

function ItemForm(props: { title: string; label: string; button: string; hint: string; onSubmit: (item: string, size: string, qty: number) => Promise<unknown>; onDone: () => void }) {
  const [item, setItem] = useState("blanket");
  const [size, setSize] = useState("double");
  const [qty, setQty] = useState("");
  const { busy, problem, run } = useAction();
  return (
    <form onSubmit={(e) => { e.preventDefault(); run(() => props.onSubmit(item, size, Number(qty)), () => { setQty(""); props.onDone(); }); }}>
      <h2>{props.title}</h2>
      <Choice label="Item" value={item} onChange={(v) => { setItem(v); setSize(ITEM_SIZES[v][0]); }} options={[["blanket", "Blankets"], ["jacket", "Jackets"]]} />
      <Choice label="Size" value={size} onChange={setSize} options={ITEM_SIZES[item].map((s): [string, string] => [s, s])} />
      <Field label={props.label} type="number" value={qty} onChange={setQty} hint={props.hint} />
      <Problem text={problem} />
      <Go disabled={busy}>{busy ? "Please wait…" : props.button}</Go>
    </form>
  );
}

/** A volunteer is bringing items back. Stock goes up only when the keeper confirms, and only once. */
function ReturnCard({ load, onDone }: { load: KeeperLoad; onDone: () => void }) {
  const { busy, problem, run } = useAction();
  return (
    <li>
      <h3>{load.unassigned} {load.item}s, {load.size_label}, coming back</h3>
      <p>A volunteer could not find a shelter for these. Count them when they arrive, then confirm.</p>
      <Problem text={problem} />
      <Go disabled={busy} onClick={() => run(() => confirmReturn(load.load_id), onDone)}>{busy ? "Please wait…" : `I received these ${load.unassigned}`}</Go>
    </li>
  );
}

export default function Keeper({ name, onSignedOut, roleChanged }: { name: string; onSignedOut: () => void; roleChanged: () => Promise<boolean> }) {
  const [stock, setStock] = useState<StockRow[] | null>(null);
  const [loads, setLoads] = useState<KeeperLoad[]>([]);
  const [problem, setProblem] = useState("");
  const [form, setForm] = useState<"" | "stock" | "load">("");
  useBackStep("keeper-form", form !== "", () => setForm(""));

  const refresh = useCallback(() => backgroundRefresh(async () => {
    const [s, l] = await Promise.all([getStock(), getMyLoads()]);
    setStock(s.stock); setLoads(l.loads); setProblem("");
  }, roleChanged, (error) => setProblem(problemText(error))), [roleChanged]);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 5000); return () => clearInterval(timer); }, [refresh]);
  const done = () => { setForm(""); refresh(); };
  const coming = loads.filter((l) => l.status === "IN_TRANSIT" && l.return_requested && l.unassigned > 0);

  // The one scene: how much is on the shelf, and the load that is out on the road now (if any). Lists stay plain.
  const shelf = stock?.reduce((sum, row) => sum + row.qty, 0) ?? null;
  const out = loads.find((l) => l.status === "IN_TRANSIT" || l.status === "CLAIMED");
  return (
    <main>
      {stock && (
        <Scene label={`${name}: stock`} houses={out ? [loadHouse(out.load_id, `${out.size} ${out.item}s`, out)] : []}
          claimed={out?.status === "CLAIMED"} unit={out ? `${out.item}s` : undefined}
          sky={{ big: shelf, words: "on the shelf" }} />
      )}
      <h1>{name}: stock</h1>
      <Problem text={problem} />
      {form === "" && (
        <>
          <Go onClick={() => setForm("stock")}>Record donated items</Go>
          <button onClick={() => setForm("load")}>Make a load</button>
        </>
      )}
      {form === "stock" && <ItemForm title="Record donated items" label="How many were donated?" button="Add to stock" hint="A whole number from 1 to 500." onSubmit={addStock} onDone={done} />}
      {form === "load" && <ItemForm title="Make a load" label="How many in this load?" button="Make the load" hint="Taken out of your stock. A volunteer can then claim it." onSubmit={makeLoad} onDone={done} />}
      {form !== "" && <button className="link" onClick={() => setForm("")}>Back</button>}

      {coming.length > 0 && (
        <>
          <h2>Returned items to confirm</h2>
          <ul className="cards">{coming.map((load) => <ReturnCard key={load.load_id} load={load} onDone={refresh} />)}</ul>
        </>
      )}

      <h2>On the shelf now</h2>
      {!stock && !problem && <Placeholder cards={1} />}
      {stock && stock.length === 0 && <p>No stock yet. Record donated items first.</p>}
      <ul className="cards stock">
        {stock?.map((row) => <li key={row.item + row.size_label}><span className="big">{row.qty}</span> {row.item}s, {row.size_label}</li>)}
      </ul>

      <h2>Our loads</h2>
      {loads.length === 0 && <p>You have not made a load yet.</p>}
      <ul className="cards">
        {loads.map((load) => (
          <li key={load.load_id}>
            <h3>{load.size} {load.item}s, {load.size_label}</h3>
            <p><strong>{LOAD_WORDS[load.status]}</strong></p>
            <LoadLedger load={load} />
          </li>
        ))}
      </ul>
      <SignOut onSignedOut={onSignedOut} />
      <AskAdminToDelete />
    </main>
  );
}
