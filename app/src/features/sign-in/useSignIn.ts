import { useMutation } from '@tanstack/react-query';

import { api } from '@/api/client';
import { SupersededError } from '@/api/errors';
import { isPageOfTheTab } from '@/api/restoredPages';
import { unwrap } from '@/api/unwrap';

import { finishSignIn } from './finishSignIn';
import { challengeOf, keepVerifier, makeVerifier } from './verifier';

async function startSignIn(): Promise<void> {
  const verifier = makeVerifier();
  const body = { challenge: await challengeOf(verifier), return_to: 'web' } as const;
  const { authorize_url } = await unwrap(api.POST('/api/v1/sign-ins', { body }));
  // The browser is sent to Hevy only from the page that somebody pressed it on.
  if (!isPageOfTheTab()) throw new SupersededError();
  // Kept only now, so that it always belongs to the address the browser is sent to.
  keepVerifier(verifier);
  location.assign(authorize_url);
}

export function useStartSignIn() {
  return useMutation({ mutationFn: startSignIn });
}

export function useFinishSignIn() {
  return useMutation({ mutationFn: finishSignIn });
}
