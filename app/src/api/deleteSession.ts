import { api, bearer } from './client';
import { ensureOk } from './unwrap';

// Nobody waits longer than this for a sign-out, not even on a connection that never answers.
export const SIGN_OUT_TIMEOUT_MS = 5_000;

/** Ends the current session at the server. The app ends its own part with `endSession`. */
export async function deleteSession(): Promise<void> {
  const signal = AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS);
  await ensureOk(api.DELETE('/api/v1/session', { signal }));
}

/** Ends one that no page took. It is let go with, so the request outlives this page. */
export async function deleteUnused(token: string): Promise<void> {
  const headers = { Authorization: bearer(token) };
  await ensureOk(api.DELETE('/api/v1/session', { headers, keepalive: true }));
}
