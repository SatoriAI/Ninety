import { useMutation } from '@tanstack/react-query';

import { api } from '@/api/client';
import { deleteSession, SIGN_OUT_TIMEOUT_MS } from '@/api/deleteSession';
import { ApiError } from '@/api/errors';
import { endSession } from '@/api/session';
import { ensureOk, unwrap } from '@/api/unwrap';

/** Taking the token out of this browser needs no server, so it happens whatever that answers. */
export function useSignOut() {
  return useMutation({ mutationFn: deleteSession, onSettled: endSession });
}

/** Every session may have ended or not: neither the request nor the question after it was answered. */
export class NotCheckedError extends Error {
  constructor(cause: unknown) {
    super('Nobody knows whether the sessions have ended', { cause });
    this.name = 'NotCheckedError';
  }
}

async function endEverySession(): Promise<void> {
  try {
    const signal = AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS);
    await ensureOk(api.DELETE('/api/v1/sessions', { signal }));
  } catch (error) {
    // The server can have done it and answered too late, so it is asked whether this one is left.
    if (await isSessionLeft()) throw error;
  }
}

async function isSessionLeft(): Promise<boolean> {
  try {
    const signal = AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS);
    await unwrap(api.GET('/api/v1/session', { signal }));
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return false;
    throw new NotCheckedError(error);
  }
}

/** Ends sessions at the server, so when that fails the person stays signed in and can try again. */
export function useSignOutEverywhere() {
  return useMutation({ mutationFn: endEverySession, onSuccess: endSession });
}
