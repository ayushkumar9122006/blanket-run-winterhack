import { accessToken } from "./auth";

export type Profile = { ref: string; role: string; status: string; display_name: string; language: string; org_id: string | null };

export type Load = {
  load_id: string;
  item: string;
  size_label: string;
  point_name: string;
  shelter_name: string;
  needed_by: "tonight" | "this_week" | "later";
  match_qty: number;
  distance_km: number;
};

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

async function get<T>(path: string): Promise<T> {
  const token = await accessToken();
  if (!token) throw new ApiError(401, "NO_TOKEN", "Please sign in again.");
  const reply = await fetch(`${import.meta.env.VITE_API_URL}${path}`, { headers: { Authorization: `Bearer ${token}` } });
  const body = await reply.json().catch(() => ({}));
  if (!reply.ok) {
    const error = body?.error;
    throw new ApiError(reply.status, error?.code ?? "ERROR", error?.message ?? "Something went wrong. Try again.");
  }
  return body as T;
}

export const getMe = () => get<Profile>("/me");
export const getLoads = () => get<{ loads: Load[] }>("/loads");
