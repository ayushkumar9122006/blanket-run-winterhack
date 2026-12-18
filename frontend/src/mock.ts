// Mock data for design checks. It works only in `npm run dev`, with
// ?mock=shelter|keeper|keeper-return|admin|volunteer|volunteer-run|volunteer-road|volunteer-changed|volunteer-nomatch|apply|confirm in the address.
// It never talks to AWS. All names are invented.
import { ApiError, type KeeperLoad, type Load, type Notice, type Org, type Run, type Stop } from "./api";

const asked = import.meta.env.DEV ? new URLSearchParams(location.search).get("mock") : null;
export const mockMode: string | null = asked && ["shelter", "keeper", "keeper-return", "admin", "volunteer", "volunteer-run", "volunteer-road", "volunteer-changed", "volunteer-nomatch", "apply", "confirm"].includes(asked) ? asked : null;

const org = (id: string, type: Org["type"], name: string, area: string, status: Org["status"], ref: string): Org =>
  ({ org_id: id, type, name, area, status, verified_how: status === "PENDING" ? null : "called the shelter", applicant_ref: ref });

const state = {
  orgs: [
    org("org_1", "shelter", "Lantern House", "Kankarbagh", "PENDING", "u_a1b2"),
    org("org_2", "collection_point", "Maidan Blanket Corner", "Gandhi Maidan", "PENDING", "u_c3d4"),
    org("org_3", "shelter", "Asha Night Shelter", "Rajendra Nagar", "APPROVED", "u_e5f6"),
    org("org_4", "shelter", "Riverside Warm Home", "Boring Road", "SUSPENDED", "u_g7h8"),
  ] as Org[],
  requests: [
    { request_id: "rq_1", item: "blanket", size_label: "any", urgency: "tonight", needed: 20, reserved: 12, delivered: 8, open: 0, status: "COVERED" },
    { request_id: "rq_2", item: "jacket", size_label: "M", urgency: "this_week", needed: 15, reserved: 0, delivered: 0, open: 15, status: "OPEN" },
    { request_id: "rq_3", item: "blanket", size_label: "single", urgency: "later", needed: 6, reserved: 0, delivered: 6, open: 0, status: "MET" },
  ],
  stock: [{ item: "blanket", size_label: "double", qty: 42 }, { item: "blanket", size_label: "single", qty: 10 }, { item: "jacket", size_label: "M", qty: 8 }],
  loads: ([
    { load_id: "ld_1", item: "blanket", size_label: "double", size: 20, delivered: 0, assigned: 20, unassigned: 0, returned: 0, status: "CLAIMED", created_at: "2026-12-18T09:00:00Z" },
    { load_id: "ld_2", item: "jacket", size_label: "M", size: 12, delivered: 0, assigned: 0, unassigned: 12, returned: 0, status: "AVAILABLE", created_at: "2026-12-18T08:00:00Z" },
  ]) as KeeperLoad[],
};

if (mockMode === "keeper-return") {
  state.loads.unshift({ load_id: "ld_3", item: "blanket", size_label: "double", size: 20, delivered: 8, assigned: 0, unassigned: 12, returned: 0, status: "IN_TRANSIT",
    created_at: "2026-12-18T10:00:00Z", return_requested: true, help_requested: false } as KeeperLoad);
}

const stop = (n: number, shelter: string, area: string, qty: number, status: Stop["status"], delivered = 0): Stop =>
  ({ stop_id: `st_${n}`, load_id: "ld_a", request_id: `rq_${n}`, shelter_name: shelter, area, qty, delivered_qty: delivered, status });

const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60000).toISOString();
const onTheRoad = ["volunteer-road", "volunteer-changed", "volunteer-nomatch"].includes(mockMode ?? "");

const volunteerState = {
  // ld_b is "taken by someone else" the moment you claim it, so the conflict message can be checked on a phone
  open: [
    { load_id: "ld_a", item: "blanket", size_label: "double", point_name: "Maidan Blanket Corner", shelter_name: "Asha Night Shelter", needed_by: "tonight", match_qty: 20, distance_km: 1.7 },
    { load_id: "ld_b", item: "jacket", size_label: "M", point_name: "Maidan Blanket Corner", shelter_name: "Lantern House", needed_by: "this_week", match_qty: 12, distance_km: 3.4 },
  ] as Load[],
  active: (mockMode === "volunteer-run" || onTheRoad ? {
    load_id: "ld_a", item: "blanket", size_label: "double", point_name: "Maidan Blanket Corner", size: 20, status: mockMode === "volunteer-run" ? "CLAIMED" : "IN_TRANSIT",
    delivered: mockMode === "volunteer-road" ? 8 : 0, assigned: mockMode === "volunteer-run" || mockMode === "volunteer-changed" ? 20 : mockMode === "volunteer-nomatch" ? 8 : 12,
    unassigned: mockMode === "volunteer-nomatch" ? 12 : 0, returned: 0, created_at: "2026-12-18T09:00:00Z",
    return_requested: false, help_requested: false,
    stops: mockMode === "volunteer-run"
      ? [stop(1, "Asha Night Shelter", "Rajendra Nagar", 8, "CONFIRMED"), stop(2, "Lantern House", "Kankarbagh", 12, "CONFIRMED")]
      : mockMode === "volunteer-changed"
        ? [stop(1, "Asha Night Shelter", "Rajendra Nagar", 8, "CONFIRMED"), { ...stop(2, "Lantern House", "Kankarbagh", 12, "PROPOSED"), expires_at: inMinutes(12.7) }]
        : mockMode === "volunteer-nomatch"
          ? [stop(1, "Asha Night Shelter", "Rajendra Nagar", 8, "CONFIRMED")]
          : [stop(1, "Asha Night Shelter", "Rajendra Nagar", 8, "DELIVERED", 8), stop(2, "Lantern House", "Kankarbagh", 12, "CONFIRMED")],
  } : null) as Run | null,
  notices: (mockMode === "volunteer-changed" || mockMode === "volunteer-nomatch" ? [{
    notice_id: "n_1", type: "ROUTE_CHANGED", read: false, created_at: new Date().toISOString(),
    data: { load_id: "ld_a", shelter_name: "Asha Night Shelter", old_qty: 20, new_qty: 8, old_needed: 20, new_needed: 8, cancelled: false },
  }] : []) as Notice[],
  past: [] as Omit<Run, "stops">[],
};

const profiles: Record<string, object> = {
  volunteer: { role: "volunteer", org: null, org_id: null },
  apply: { role: "volunteer", org: null, org_id: null },
  "volunteer-run": { role: "volunteer", org: null, org_id: null },
  "volunteer-road": { role: "volunteer", org: null, org_id: null },
  shelter: { role: "shelter", org: org("org_3", "shelter", "Asha Night Shelter", "Rajendra Nagar", "APPROVED", "u_me"), org_id: "org_3" },
  "keeper-return": { role: "keeper", org: org("org_5", "collection_point", "Maidan Blanket Corner", "Gandhi Maidan", "APPROVED", "u_me"), org_id: "org_5" },
  "volunteer-changed": { role: "volunteer", org: null, org_id: null },
  "volunteer-nomatch": { role: "volunteer", org: null, org_id: null },
  keeper: { role: "keeper", org: org("org_5", "collection_point", "Maidan Blanket Corner", "Gandhi Maidan", "APPROVED", "u_me"), org_id: "org_5" },
  admin: { role: "admin", org: null, org_id: null },
};

const adminState = {
  loads: [
    { load_id: "ld_a", item: "blanket", size_label: "double", size: 20, delivered: 8, assigned: 0, unassigned: 12, returned: 0, return_requested: false, help_requested: true, point_id: "org_5" },
    { load_id: "ld_c", item: "blanket", size_label: "single", size: 10, delivered: 0, assigned: 10, unassigned: 0, returned: 0, return_requested: false, help_requested: false, point_id: "org_5" },
  ],
  requests: [
    { request_id: "rq_1", shelter: "Lantern House", item: "blanket", size_label: "any", urgency: "tonight", open: 14 },
    { request_id: "rq_2", shelter: "Asha Night Shelter", item: "blanket", size_label: "double", urgency: "this_week", open: 6 },
  ],
};
const audit = (n: number, action: string, entity: string, id: string, actor: string) =>
  ({ actor_ref: actor, action, entity, entity_id: id, before: null, after: null, at: `2026-12-18T10:${String(30 - n).padStart(2, "0")}:00Z` });
const adminHistory = [
  audit(0, "LOAD_STUCK", "load", "ld_a", "system"), audit(1, "STOP_DELIVERED", "stop", "st_1", "u_4f2a"),
  audit(2, "REQUEST_REDUCED", "request", "rq_1", "u_9c1d"), audit(3, "LOAD_PICKED_UP", "load", "ld_a", "u_4f2a"),
  audit(4, "LOAD_CLAIMED", "load", "ld_a", "u_4f2a"),
];

function volunteerRun(id: string, status: Run["status"]): Run {
  const run = volunteerState.active;
  if (!run || run.load_id !== id || run.status !== status) throw new ApiError(409, "WRONG_STATUS", "This load is not in the right state for that. Check your run for the latest.");
  return run;
}

function mockClaim(id: string): Run {
  const index = volunteerState.open.findIndex((l) => l.load_id === id);
  if (volunteerState.active) throw new ApiError(409, "ACTIVE_LOAD_EXISTS", "You already have a load. Finish or release it first.");
  if (id === "ld_b" || index < 0) {
    volunteerState.open = volunteerState.open.filter((l) => l.load_id !== id);
    throw new ApiError(409, "ALREADY_CLAIMED", "Another volunteer claimed this load. Pick another one.");
  }
  volunteerState.open.splice(index, 1);
  volunteerState.active = {
    load_id: id, item: "blanket", size_label: "double", point_name: "Maidan Blanket Corner", size: 20, status: "CLAIMED",
    delivered: 0, assigned: 20, unassigned: 0, returned: 0, created_at: "2026-12-18T09:00:00Z",
    stops: [stop(1, "Asha Night Shelter", "Rajendra Nagar", 8, "CONFIRMED"), stop(2, "Lantern House", "Kankarbagh", 12, "CONFIRMED")],
  };
  return volunteerState.active;
}

function mockDeliver(stopId: string, qty: number): Run {
  const run = volunteerState.active;
  const found = run?.stops.find((s) => s.stop_id === stopId);
  if (!run || !found || run.status !== "IN_TRANSIT" || found.status !== "CONFIRMED") throw new ApiError(409, "WRONG_STATUS", "This stop cannot be delivered now. Check your run for the latest stops.");
  if (qty > found.qty) throw new ApiError(409, "WRONG_STATUS", `This stop now needs only ${found.qty}. Deliver ${found.qty} or fewer.`);
  Object.assign(found, { status: "DELIVERED", delivered_qty: qty });
  Object.assign(run, { delivered: run.delivered + qty, assigned: run.assigned - found.qty, unassigned: run.unassigned + found.qty - qty });
  if (run.assigned === 0 && run.unassigned === 0) {
    run.status = "CLOSED";
    volunteerState.past.unshift({ ...run });
    volunteerState.active = null;
  }
  return run;
}

/** accept or reject an offered stop, or reject a confirmed one after pickup. In the mock no other shelter ever matches. */
function mockAnswer(stopId: string, accept: boolean): Run {
  const run = volunteerState.active;
  const found = run?.stops.find((s) => s.stop_id === stopId);
  if (!run || !found || !(found.status === "PROPOSED" || (!accept && found.status === "CONFIRMED" && run.status === "IN_TRANSIT"))) {
    throw new ApiError(409, "WRONG_STATUS", "This offer is no longer open. Check your run for the latest stops.");
  }
  if (accept) { found.status = "CONFIRMED"; delete found.expires_at; return run; }
  found.status = "CANCELLED";
  Object.assign(run, { assigned: run.assigned - found.qty, unassigned: run.unassigned + found.qty });
  return run;
}

// For the screenshot script only: the shelter lowers what this stop needs, as if a request was reduced.
if (mockMode) (window as any).mockCut = (stopId: string, qty: number) => {
  const found = volunteerState.active?.stops.find((s) => s.stop_id === stopId);
  if (found && volunteerState.active) { volunteerState.active.assigned -= found.qty - qty; volunteerState.active.unassigned += found.qty - qty; found.qty = qty; }
};

export async function mockCall(method: string, path: string, body?: any): Promise<unknown> {
  const key = `${method} ${path.replace(/\?limit=\d+$/, "").replace(/\/(rq|org|ld|st)_\w+/, "/{id}").replace(/\/u_\w+/, "/{ref}")}`;
  const id = path.split("/")[2];
  switch (key) {
    case "GET /me": return { ref: "u_me", status: "ACTIVE", display_name: "Demo", language: "en", ...profiles[mockMode!] };
    case "DELETE /me": return {};
    case "PATCH /me": return { ref: "u_me", status: "ACTIVE", display_name: "Demo", language: body.language, ...profiles[mockMode!] };
    case "GET /dashboard": {
      const on = adminState.loads;
      return {
        totals: { delivered: on.reduce((n, l) => n + l.delivered, 0), on_the_road: on.reduce((n, l) => n + l.assigned + l.unassigned, 0), still_needed: adminState.requests.reduce((n, r) => n + r.open, 0) },
        pending_orgs: state.orgs.filter((o) => o.status === "PENDING").length, loads_on_the_road: on, loads_needing_help: on.filter((l) => l.help_requested), open_requests: adminState.requests,
      };
    }
    case "GET /audit": return { entries: adminHistory, next: null };
    case "POST /loads/{id}/reassign": {
      const found = adminState.loads.find((l) => l.load_id === id)!;
      if (body.qty > found.unassigned) throw new ApiError(409, "WRONG_STATUS", "Only unassigned items on the road, with no return requested, can be reassigned.");
      Object.assign(found, { assigned: found.assigned + body.qty, unassigned: found.unassigned - body.qty, help_requested: found.unassigned - body.qty > 0 });
      adminHistory.unshift(audit(-1, "LOAD_REASSIGNED", "load", id, "u_me"));
      return found;
    }
    case "GET /loads": return { loads: volunteerState.open };
    case "GET /my-runs": return { active: volunteerState.active, past: volunteerState.past };
    case "POST /loads/{id}/claim": return mockClaim(id);
    case "POST /loads/{id}/release": {
      const run = volunteerRun(id, "CLAIMED");
      volunteerState.open.unshift({ load_id: id, item: run.item, size_label: run.size_label, point_name: run.point_name, shelter_name: run.stops[0].shelter_name, needed_by: "tonight", match_qty: run.size, distance_km: 1.7 });
      volunteerState.active = null;
      return { ...run, status: "AVAILABLE", assigned: 0, unassigned: run.size, stops: [] };
    }
    case "POST /loads/{id}/pickup": return Object.assign(volunteerRun(id, "CLAIMED"), { status: "IN_TRANSIT" });
    case "POST /stops/{id}/deliver": return mockDeliver(id, body.qty);
    case "GET /notices": return { notices: volunteerState.notices };
    case "POST /stops/{id}/accept": return mockAnswer(id, true);
    case "POST /stops/{id}/reject": return mockAnswer(id, false);
    case "POST /loads/{id}/hold": {
      const run = volunteerRun(id, "IN_TRANSIT");
      if (body?.help) run.help_requested = true;
      return run;
    }
    case "POST /loads/{id}/return": return Object.assign(volunteerRun(id, "IN_TRANSIT"), { return_requested: true });
    case "POST /loads/{id}/confirm-return": {
      const found = state.loads.find((l) => l.load_id === id);
      if (!found || !found.return_requested) throw new ApiError(409, "WRONG_STATUS", "No return is waiting for this load.");
      Object.assign(found, { returned: found.returned + found.unassigned, unassigned: 0, return_requested: false });
      return found;
    }
    case "GET /requests": return { requests: state.requests };
    case "POST /requests": {
      const made = { request_id: `rq_${state.requests.length + 1}`, ...body, reserved: 0, delivered: 0, open: body.needed, status: "OPEN" };
      state.requests.unshift(made);
      return made;
    }
    case "PATCH /requests/{id}": {
      const found = state.requests.find((r) => r.request_id === id)!;
      if (body.cancel) Object.assign(found, { status: "CANCELLED", open: 0, reserved: 0, needed: found.delivered });
      else Object.assign(found, { needed: body.needed, open: Math.max(0, body.needed - found.reserved - found.delivered) });
      return found;
    }
    case "GET /stock": return { stock: state.stock };
    case "POST /stock": {
      const row = state.stock.find((r) => r.item === body.item && r.size_label === body.size_label);
      if (row) row.qty += body.add; else state.stock.push({ item: body.item, size_label: body.size_label, qty: body.add });
      return row ?? state.stock[state.stock.length - 1];
    }
    case "GET /loads?mine=1": return { loads: state.loads };
    case "POST /loads": {
      const made = { load_id: `ld_${state.loads.length + 1}`, ...body, delivered: 0, assigned: 0, unassigned: body.size, returned: 0, status: "AVAILABLE", created_at: new Date().toISOString() };
      state.loads.unshift(made);
      return made;
    }
    case "GET /orgs": return { orgs: state.orgs };
    case "PATCH /orgs/{id}": {
      const found = state.orgs.find((o) => o.org_id === id)!;
      found.status = body.status;
      return found;
    }
    case "PATCH /users/{ref}/status": return { ref: id, status: body.status };
    case "POST /org-applications": return org("org_new", body.type, body.name, body.area, "PENDING", "u_me");
  }
  throw new Error(`mock: no ${key}`);
}
