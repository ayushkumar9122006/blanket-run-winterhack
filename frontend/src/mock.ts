// Mock data for design checks. It works only in `npm run dev`, with ?mock=shelter|keeper|admin|volunteer|apply|confirm in the address.
// It never talks to AWS. All names are invented.
import type { Org } from "./api";

const asked = import.meta.env.DEV ? new URLSearchParams(location.search).get("mock") : null;
export const mockMode: string | null = asked && ["shelter", "keeper", "admin", "volunteer", "apply", "confirm"].includes(asked) ? asked : null;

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
  loads: [
    { load_id: "ld_1", item: "blanket", size_label: "double", size: 20, delivered: 0, assigned: 20, unassigned: 0, returned: 0, status: "CLAIMED", created_at: "2026-12-18T09:00:00Z" },
    { load_id: "ld_2", item: "jacket", size_label: "M", size: 12, delivered: 0, assigned: 0, unassigned: 12, returned: 0, status: "AVAILABLE", created_at: "2026-12-18T08:00:00Z" },
  ],
};

const profiles: Record<string, object> = {
  volunteer: { role: "volunteer", org: org("org_9", "shelter", "Lantern House", "Kankarbagh", "PENDING", "u_me"), org_id: null },
  apply: { role: "volunteer", org: null, org_id: null },
  shelter: { role: "shelter", org: org("org_3", "shelter", "Asha Night Shelter", "Rajendra Nagar", "APPROVED", "u_me"), org_id: "org_3" },
  keeper: { role: "keeper", org: org("org_5", "collection_point", "Maidan Blanket Corner", "Gandhi Maidan", "APPROVED", "u_me"), org_id: "org_5" },
  admin: { role: "admin", org: null, org_id: null },
};

export async function mockCall(method: string, path: string, body?: any): Promise<unknown> {
  const key = `${method} ${path.replace(/\/(rq|org)_\w+/, "/{id}").replace(/\/u_\w+/, "/{ref}")}`;
  const id = path.split("/")[2];
  switch (key) {
    case "GET /me": return { ref: "u_me", status: "ACTIVE", display_name: "Demo", language: "en", ...profiles[mockMode!] };
    case "GET /loads": return { loads: [] };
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
