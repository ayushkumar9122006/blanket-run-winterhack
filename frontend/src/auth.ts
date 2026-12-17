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

export const configured = Boolean(poolId && clientId && import.meta.env.VITE_API_URL);

const pool = configured ? new CognitoUserPool({ UserPoolId: poolId!, ClientId: clientId! }) : null;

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

export function signOut(): void {
  pool?.getCurrentUser()?.signOut();
}

// The access token is only 15 minutes long. getSession refreshes it when needed.
export function accessToken(): Promise<string | null> {
  return new Promise((resolve) => {
    const user = pool?.getCurrentUser();
    if (!user) return resolve(null);
    user.getSession((error: Error | null, session: { isValid(): boolean; getAccessToken(): { getJwtToken(): string } } | null) =>
      resolve(!error && session?.isValid() ? session.getAccessToken().getJwtToken() : null),
    );
  });
}
