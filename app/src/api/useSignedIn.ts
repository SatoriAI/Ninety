import { useSyncExternalStore } from 'react';

import { isSignedIn, onSessionChange, wasAccountDeleted } from './session';

export function useSignedIn(): boolean {
  return useSyncExternalStore(onSessionChange, isSignedIn);
}

export function useAccountDeleted(): boolean {
  return useSyncExternalStore(onSessionChange, wasAccountDeleted);
}
