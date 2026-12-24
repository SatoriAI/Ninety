import { api } from './client';
import { ensureOk } from './unwrap';

// Nobody waits longer than this for a sign-out, not even on a connection that never answers.
export const SIGN_OUT_TIMEOUT_MS = 5_000;

/** Ends the current session at the server. The app ends its own part with `endSession`. */
export async function deleteSession(): Promise<void> {
  const signal = AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS);
  await ensureOk(api.DELETE('/api/v1/session', { signal }));
}
