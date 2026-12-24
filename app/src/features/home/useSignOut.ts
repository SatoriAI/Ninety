import { useMutation } from '@tanstack/react-query';

import { api } from '@/api/client';
import { deleteSession, SIGN_OUT_TIMEOUT_MS } from '@/api/deleteSession';
import { endSession } from '@/api/session';
import { ensureOk } from '@/api/unwrap';

/** Taking the token out of this browser needs no server, so it happens whatever that answers. */
export function useSignOut() {
  return useMutation({ mutationFn: deleteSession, onSettled: endSession });
}

/** Ends sessions at the server, so when that fails the person stays signed in and can try again. */
export function useSignOutEverywhere() {
  return useMutation({
    mutationFn: () => {
      const signal = AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS);
      return ensureOk(api.DELETE('/api/v1/sessions', { signal }));
    },
    onSuccess: endSession,
  });
}
