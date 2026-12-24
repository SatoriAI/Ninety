import { api } from '@/api/client';
import { startSession } from '@/api/session';
import { unwrap } from '@/api/unwrap';
import type { MessageKey } from '@/i18n/t';

import { errorMessages, parseReturn } from './parseReturn';
import { takeReturnedFragment } from './returnedFragment';
import { takeVerifier } from './verifier';

/** The browser came back without a session to ask for. `messageKey` says why. */
export class NotReturnedError extends Error {
  readonly messageKey: MessageKey;

  constructor(messageKey: MessageKey) {
    super('There is no code to finish a sign-in with');
    this.name = 'NotReturnedError';
    this.messageKey = messageKey;
  }
}

/** Takes the code and the verifier before it asks, so a second call has nothing left to send. */
export async function finishSignIn(): Promise<void> {
  const returned = parseReturn(takeReturnedFragment());
  if (returned === null) throw new NotReturnedError('signInReturn.nothing');
  const verifier = takeVerifier();
  if ('error' in returned) throw new NotReturnedError(errorMessages[returned.error]);
  // Another browser started this sign-in, or this address was already used.
  if (verifier === null) throw new NotReturnedError('signInReturn.expired');

  const body = { code: returned.code, verifier, delivery: 'token' } as const;
  const { token } = await unwrap(api.POST('/api/v1/session', { body }));
  if (token === null) throw new Error('The API returned no token for the delivery `token`');
  startSession(token);
}
