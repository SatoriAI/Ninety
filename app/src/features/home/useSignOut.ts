import { useMutation } from '@tanstack/react-query';

import { api } from '@/api/client';
import { endSession } from '@/api/session';
import { ensureOk } from '@/api/unwrap';

export function useSignOut() {
  return useMutation({
    mutationFn: () => ensureOk(api.DELETE('/api/v1/session')),
    onSuccess: endSession,
  });
}

export function useSignOutEverywhere() {
  return useMutation({
    mutationFn: () => ensureOk(api.DELETE('/api/v1/sessions')),
    onSuccess: endSession,
  });
}
