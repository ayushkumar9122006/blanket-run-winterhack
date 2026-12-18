// The 5-second background refresh of a page. Kept apart from React so it can be tested on its own.

/**
 * Runs one background refresh. A 403 ("Your account cannot do this.") can mean the role just changed, for example an
 * admin approved this volunteer as a shelter a moment ago. Then the profile is read again at once and no error is
 * shown: the right page for the new role takes over. If the role is the same, the error is shown as before.
 * Button presses do not come through here: they keep showing their own errors.
 */
export async function backgroundRefresh(
  load: () => Promise<void>,
  roleChanged: () => Promise<boolean>,
  show: (error: unknown) => void,
): Promise<void> {
  try {
    await load();
  } catch (error) {
    if (isForbidden(error) && await roleChanged().catch(() => false)) return;
    show(error);
  }
}

function isForbidden(error: unknown): boolean {
  return typeof error === "object" && error !== null && (error as { status?: unknown }).status === 403;
}
