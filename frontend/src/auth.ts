// Sign up, confirm email and sign in with Cognito. The browser never sends a role: the server decides it.
import {
  AuthenticationDetails,
  CognitoUser,
  CognitoUserAttribute,
  CognitoUserPool,
} from "amazon-cognito-identity-js";
import { cognitoText } from "./text";

const poolId = import.meta.env.VITE_USER_POOL_ID as string | undefined;
const clientId = import.meta.env.VITE_USER_POOL_CLIENT_ID as string | undefined;

// The "local" build (npm run build:local, used only by scripts/local.py) signs in by picking a demo user. That whole
// path sits behind this one build-time test. In the production build the test is false and the code is removed.
export const configured = import.meta.env.MODE === "localdev" || Boolean(poolId && clientId && import.meta.env.VITE_API_URL);

const pool = poolId && clientId ? new CognitoUserPool({ UserPoolId: poolId!, ClientId: clientId! }) : null;

function userFor(email: string): CognitoUser {
  return new CognitoUser({ Username: email.trim().toLowerCase(), Pool: pool! });
}

// Cognito errors are technical. Give people a sentence that says what to do next (text.ts has it in both languages).
export function friendly(error: unknown): string {
  return cognitoText((error as { name?: string })?.name ?? "");
}

export function signUp(email: string, password: string): Promise<void> {
  return new Promise((resolve, reject) => {
    pool!.signUp(email.trim().toLowerCase(), password, [new CognitoUserAttribute({ Name: "email", Value: email.trim().toLowerCase() })], [], (error) =>
      error ? reject(error) : resolve(),
    );
  });
}

export function confirm(email: string, code: string): Promise<void> {
  return new Promise((resolve, reject) => {
    userFor(email).confirmRegistration(code.trim(), true, (error) => (error ? reject(error) : resolve()));
  });
}

export function resendCode(email: string): Promise<void> {
  return new Promise((resolve, reject) => {
    userFor(email).resendConfirmationCode((error) => (error ? reject(error) : resolve()));
  });
}

export function signIn(email: string, password: string): Promise<void> {
  const details = new AuthenticationDetails({ Username: email.trim().toLowerCase(), Password: password });
  return new Promise((resolve, reject) => {
    userFor(email).authenticateUser(details, { onSuccess: () => resolve(), onFailure: reject });
  });
}

const LOCAL_USER = "blanket-local-user";

/** Local build only: remember which demo user was picked. The token sent to the server is "local:<user>". */
export function localSignIn(user: string): void {
  localStorage.setItem(LOCAL_USER, user);
}

export function signOut(): void {
  if (import.meta.env.MODE === "localdev") localStorage.removeItem(LOCAL_USER);
  pool?.getCurrentUser()?.signOut();
}

// The access token is only 15 minutes long. getSession refreshes it when needed.
export function accessToken(): Promise<string | null> {
  if (import.meta.env.MODE === "localdev") {
    const user = localStorage.getItem(LOCAL_USER);
    return Promise.resolve(user ? `local:${user}` : null);
  }
  return new Promise((resolve) => {
    const user = pool?.getCurrentUser();
    if (!user) return resolve(null);
    user.getSession((error: Error | null, session: { isValid(): boolean; getAccessToken(): { getJwtToken(): string } } | null) =>
      resolve(!error && session?.isValid() ? session.getAccessToken().getJwtToken() : null),
    );
  });
}
