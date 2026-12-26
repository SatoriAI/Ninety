import { api } from '@/api/client';
import { deleteSession, deleteUnused } from '@/api/deleteSession';
import { isSignedIn, startSession } from '@/api/session';
import { unwrap } from '@/api/unwrap';
import type { MessageKey } from '@/i18n/t';

import { errorMessages, parseReturn, type SignInError } from './parseReturn';
import { takeReturnedFragment } from './returnedFragment';
import { markFinishing, takeVerifier } from './verifier';

/** The browser came back without a session to ask for. `messageKey` says why. */
export class NotReturnedError extends Error {
  readonly messageKey: MessageKey;
  /** Set when a sign-in failed, and null when there was none to finish. */
  readonly reason: SignInError | null;

  constructor(messageKey: MessageKey, reason: SignInError | null = null) {
    super('There is no code to finish a sign-in with');
    this.name = 'NotReturnedError';
    this.messageKey = messageKey;
    this.reason = reason;
  }
}

/** Takes the code and the verifier before it asks, so a second call has nothing left to send. */
export async function finishSignIn(): Promise<void> {
  const returned = parseReturn(takeReturnedFragment());
  if (returned === null) throw new NotReturnedError('signInReturn.nothing');
  const verifier = takeVerifier();
  if ('error' in returned)
    throw new NotReturnedError(errorMessages[returned.error], returned.error);
  // Another browser started this sign-in, or this address was already used.
  if (verifier === null) throw new NotReturnedError('signInReturn.expired');

  const finishing = markFinishing();
  try {
    const body = { code: returned.code, verifier, delivery: 'token' } as const;
    const { token } = await unwrap(api.POST('/api/v1/session', { body }));
    if (token === null) throw new Error('The API returned no token for the delivery `token`');
    // The new token replaces the one the app holds, and nobody could end that session afterwards.
    // The new sign-in is worth more than ending the old one, so a failure is let go. The old session
    // can then live at the server until it is out of date, but nothing of this tab is sent with it.
    if (finishing.isStillThis() && isSignedIn()) await deleteSession().catch(() => {});
    if (!finishing.isStillThis()) {
      // Somebody signed in here since, and this one would take their place.
      await deleteUnused(token).catch(() => {});
      throw new NotReturnedError('signInReturn.expired');
    }
    startSession(token);
  } finally {
    finishing.end();
  }
}
