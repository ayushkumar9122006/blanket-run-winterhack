// Sign up, confirm email and sign in with Cognito. The browser never sends a role: the server decides it.
import {
  AuthenticationDetails,
  CognitoUser,
  CognitoUserAttribute,
  CognitoUserPool,
} from "amazon-cognito-identity-js";

const poolId = import.meta.env.VITE_USER_POOL_ID as string | undefined;
const clientId = import.meta.env.VITE_USER_POOL_CLIENT_ID as string | undefined;

export const configured = Boolean(poolId && clientId && import.meta.env.VITE_API_URL);

const pool = configured ? new CognitoUserPool({ UserPoolId: poolId!, ClientId: clientId! }) : null;

function userFor(email: string): CognitoUser {
  return new CognitoUser({ Username: email.trim().toLowerCase(), Pool: pool! });
}

// Cognito errors are technical. Give people a sentence that says what to do next.
export function friendly(error: unknown): string {
  const name = (error as { name?: string })?.name ?? "";
  const messages: Record<string, string> = {
    UsernameExistsException: "This email already has an account. Use Sign in instead.",
    InvalidPasswordException: "Use at least 10 characters, with a lower case letter, an upper case letter and a number.",
    CodeMismatchException: "That code is not right. Check your email and try again.",
    ExpiredCodeException: "That code has expired. Choose 'Send a new code'.",
    NotAuthorizedException: "The email or password is not right. Try again.",
    UserNotConfirmedException: "Confirm your email first. Enter the code we sent you.",
    InvalidParameterException: "Check the email address and password, then try again.",
    LimitExceededException: "Too many tries. Wait a few minutes, then try again.",
    TooManyRequestsException: "Too many tries. Wait a few minutes, then try again.",
  };
  return messages[name] ?? "Something went wrong. Check your connection and try again.";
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
