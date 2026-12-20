import { accessToken } from "./auth";
import { actionId, sendWithKey, type KeyBook } from "./idempotency";
import { mockCall, mockMode } from "./mock";
import { newId } from "./uuid";

export type Org = {
  org_id: string; type: "shelter" | "collection_point"; name: string; area: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "SUSPENDED"; verified_how: string | null; applicant_ref: string;
};
export type Profile = {
  ref: string; role: string; status: string; display_name: string; language: string; org_id: string | null;
  org: Org | null;
};
export type Load = {
  load_id: string; item: string; size_label: string; point_name: string; shelter_name: string;
  needed_by: "tonight" | "this_week" | "later"; match_qty: number; distance_km: number;
};
export type KeeperLoad = {
  load_id: string; item: string; size_label: string; size: number; delivered: number; assigned: number;
  unassigned: number; returned: number; status: "AVAILABLE" | "CLAIMED" | "IN_TRANSIT" | "CLOSED"; created_at: string;
  return_requested?: boolean; help_requested?: boolean; rejected_request_ids?: string[];
};
export type Request = {
  request_id: string; item: string; size_label: string; urgency: "tonight" | "this_week" | "later";
  needed: number; reserved: number; delivered: number; open: number;
  status: "OPEN" | "PARTLY_COVERED" | "COVERED" | "MET" | "CANCELLED";
};
export type Stop = {
  stop_id: string; load_id: string; request_id: string; shelter_name: string; area: string; qty: number; delivered_qty: number;
  status: "PROPOSED" | "CONFIRMED" | "DELIVERED" | "CANCELLED"; expires_at?: string;
};
export type Run = KeeperLoad & { point_name: string; stops: Stop[] };
export type Notice = { notice_id: string; type: string; read: boolean; created_at: string; data: Record<string, any> };
export type MyRuns = { active: Run | null; past: Omit<Run, "stops">[] };
export type LedgerLoad = {
  load_id: string; item: string; size_label: string; size: number; delivered: number; assigned: number; unassigned: number;
  returned: number; return_requested: boolean; help_requested: boolean; point_id: string;
};
export type OpenRequest = { request_id: string; shelter: string; item: string; size_label: string; urgency: "tonight" | "this_week" | "later"; open: number };
export type Dashboard = {
  totals: { delivered: number; on_the_road: number; still_needed: number }; pending_orgs: number;
  loads_on_the_road: LedgerLoad[]; loads_needing_help: LedgerLoad[]; open_requests: OpenRequest[];
};
export type AuditEntry = { actor_ref: string; action: string; entity: string; entity_id: string; before: unknown; after: unknown; at: string };
export type StockRow = { item: string; size_label: string; qty: number };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

// The local build talks to the page's own address (scripts/local.py serves both). The AWS build uses the API Gateway address.
const apiBase = import.meta.env.MODE === "localdev" ? "" : import.meta.env.VITE_API_URL;

export const CALL_TIMEOUT_MS = 20000; // API Gateway itself gives up after 30 seconds

const keys: KeyBook = new Map(); // see idempotency.ts: kept after a network failure or a 5xx, dropped after any other answer

// Set while an account is being deleted. From then on no call leaves this page (not even the 5-second refresh), so a
// GET /me cannot make a new profile after the old one is gone. allowCalls() opens the page again after a new sign-in.
let stopped = false;
export const allowCalls = () => { stopped = false; };
export const callsAreStopped = () => stopped;

async function send<T>(method: string, path: string, body?: unknown, evenIfStopped = false): Promise<T> {
  if (stopped && !evenIfStopped) throw new ApiError(0, "STOPPED", "");
  if (mockMode) return mockCall(method, path, body) as Promise<T>;
  const token = await accessToken();
  if (!token) throw new ApiError(401, "NO_TOKEN", "Please sign in again.");
  // A call that never answers must not leave a button on "Please wait" for ever: after CALL_TIMEOUT_MS it counts as a
  // network failure (the same calm message, and the same Idempotency-Key is used when the person tries again).
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), CALL_TIMEOUT_MS);
  const call = (extra: Record<string, string>) => fetch(`${apiBase}${path}`, {
    method, headers: { Authorization: `Bearer ${token}`, ...extra }, body: body === undefined ? undefined : JSON.stringify(body), signal: controller.signal,
  });
  let reply: Response;
  let data: any;
  try {
    reply = method === "GET" ? await call({}) : await sendWithKey(keys, actionId(method, path, body), newId,
      (key) => call({ "Content-Type": "application/json", "Idempotency-Key": key }));
    data = await reply.json().catch(() => ({}));
  } finally {
    clearTimeout(timer);
  }
  if (!reply.ok) {
    const error = data?.error;
    throw new ApiError(reply.status, error?.code ?? "ERROR", error?.message ?? "Something went wrong. Try again.");
  }
  return data as T;
}

export const getMe = () => send<Profile>("GET", "/me");
export const setLanguage = (language: "en" | "hi") => send<Profile>("PATCH", "/me", { language });
export async function deleteMe(): Promise<void> {
  stopped = true;
  try {
    await send<unknown>("DELETE", "/me", undefined, true);
  } catch (error) {
    stopped = false; // nothing was deleted (for example 409 ITEMS_IN_TRANSIT): the page carries on
    throw error;
  }
}
export const getDashboard = () => send<Dashboard>("GET", "/dashboard");
export const getAudit = (limit = 50) => send<{ entries: AuditEntry[]; next: string | null }>("GET", `/audit?limit=${limit}`);
export const reassignLoad = (loadId: string, requestId: string, qty: number) =>
  send<unknown>("POST", `/loads/${loadId}/reassign`, { request_id: requestId, qty });
export const getLoads = () => send<{ loads: Load[] }>("GET", "/loads");
export const applyForOrg = (type: string, name: string, area: string) => send<Org>("POST", "/org-applications", { type, name, area });
export const getRequests = () => send<{ requests: Request[] }>("GET", "/requests");
export const createRequest = (item: string, size_label: string, urgency: string, needed: number) =>
  send<Request>("POST", "/requests", { item, size_label, urgency, needed });
export const changeRequest = (id: string, change: { needed: number } | { cancel: true }) => send<Request>("PATCH", `/requests/${id}`, change);
export const getStock = () => send<{ stock: StockRow[] }>("GET", "/stock");
export const addStock = (item: string, size_label: string, add: number) => send<StockRow>("POST", "/stock", { item, size_label, add });
export const getMyLoads = () => send<{ loads: KeeperLoad[] }>("GET", "/loads?mine=1");
export const makeLoad = (item: string, size_label: string, size: number) => send<KeeperLoad>("POST", "/loads", { item, size_label, size });
export const getOrgs = () => send<{ orgs: Org[] }>("GET", "/orgs");
export const setOrgStatus = (id: string, status: string, verified_how?: string) =>
  send<Org>("PATCH", `/orgs/${id}`, verified_how ? { status, verified_how } : { status });
export const setUserStatus = (ref: string, status: "ACTIVE" | "SUSPENDED") => send<Profile>("PATCH", `/users/${ref}/status`, { status });
export const getMyRuns = () => send<MyRuns>("GET", "/my-runs");
export const claimLoad = (id: string) => send<Run>("POST", `/loads/${id}/claim`);
export const releaseLoad = (id: string) => send<Run>("POST", `/loads/${id}/release`);
export const pickupLoad = (id: string) => send<Run>("POST", `/loads/${id}/pickup`);
export const deliverStop = (id: string, qty: number) => send<Run>("POST", `/stops/${id}/deliver`, { qty });
export const getNotices = () => send<{ notices: Notice[] }>("GET", "/notices");
export const acceptStop = (id: string) => send<Run>("POST", `/stops/${id}/accept`);
export const rejectStop = (id: string) => send<Run>("POST", `/stops/${id}/reject`);
export const holdLoad = (id: string, help = false) => send<Run>("POST", `/loads/${id}/hold`, help ? { help: true } : {});
export const returnLoad = (id: string) => send<Run>("POST", `/loads/${id}/return`);
export const confirmReturn = (id: string) => send<KeeperLoad>("POST", `/loads/${id}/confirm-return`);
