// The show-password button: what the password box and its button look like for each state.
// Kept apart from React so the rule can be tested on its own. The password itself never passes through here.

export type PasswordView = {
  type: "password" | "text";
  pressed: boolean;
  labelKey: "auth.showPassword" | "auth.hidePassword";
};

/** Hidden by default. The button is a toggle: aria-pressed says whether the password is shown. */
export function passwordView(shown: boolean): PasswordView {
  return shown
    ? { type: "text", pressed: true, labelKey: "auth.hidePassword" }
    : { type: "password", pressed: false, labelKey: "auth.showPassword" };
}

export const HIDDEN = false;
