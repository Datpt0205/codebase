/**
 * The pages a person opens without signing in, and the only ones. The first
 * administrator of a deployment without AD has no account to sign in with:
 * `/setup` makes it with the setup code IT printed on the host. `AuthProvider`
 * does not start the sign-in on these, and `AppFrame` draws them without the
 * shell. Exact paths: a page under one is not public by being under it.
 */
const SIGN_IN_FREE_PATHS: readonly string[] = ["/setup"];

export function isSignInFree(pathname: string): boolean {
  return SIGN_IN_FREE_PATHS.includes(pathname);
}
