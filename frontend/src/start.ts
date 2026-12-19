// Stage 7d: "I am a..." before sign-in. This is ONLY a screen choice, kept in React memory.
// It must never reach the server, a header, storage or the URL: the server alone decides role, status and ownership.
// So this file has no browser calls at all, and api.ts and auth.ts never import it (tests/start.test.ts checks both).
import type { TextKey } from "./text.ts";

export type Choice = "volunteer" | "shelter" | "keeper" | "admin";

/** The four cards of step 1, in order. Nothing is preselected: a new visitor always starts with `null`. */
export const CHOICES: { choice: Choice; title: TextKey; hint: TextKey; signin: TextKey }[] = [
  { choice: "volunteer", title: "start.volunteer", hint: "start.volunteerHint", signin: "start.signinVolunteer" },
  { choice: "shelter", title: "start.shelter", hint: "start.shelterHint", signin: "start.signinShelter" },
  { choice: "keeper", title: "start.keeper", hint: "start.keeperHint", signin: "start.signinKeeper" },
  { choice: "admin", title: "start.admin", hint: "start.adminHint", signin: "start.signinAdmin" },
];

/** What step 2 shows besides email, password and Sign in. */
export function linksFor(choice: Choice) {
  return {
    signUp: choice === "volunteer",    // "New here? Create an account" (the existing sign-up)
    applyForm: choice === "shelter" || choice === "keeper", // the existing application form link; nothing in the form is preselected
    adminNote: choice === "admin",     // admin accounts are made by the team, never in the app
  };
}

/** "Change" goes back to step 1 with nothing chosen. */
export const change = (): Choice | null => null;

// Each card is one role. The server's role is the only one that counts; this only decides whether to say a line.
const CARD_OF_ROLE: Record<string, Choice> = { volunteer: "volunteer", shelter: "shelter", keeper: "keeper", admin: "admin" };

/** The calm line for after sign-in, when the real role is not the card chosen. Otherwise null. */
export function mismatchKey(choice: Choice | null, role: string): TextKey | null {
  const card = CARD_OF_ROLE[role];
  if (!choice || !card || card === choice) return null;
  return `start.mismatch.${role}` as TextKey;
}
