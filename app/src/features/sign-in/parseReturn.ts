import type { components } from '@/api/schema';
import type { MessageKey } from '@/i18n/t';

export type SignInError = components['schemas']['SignInError'];
export type Returned = { code: string } | { error: SignInError } | null;

export const errorMessages = {
  access_denied: 'signInReturn.accessDenied',
  sign_in_expired: 'signInReturn.expired',
  hevy_unavailable: 'signInReturn.hevyUnavailable',
  sign_in_failed: 'signInReturn.failed',
} as const satisfies Record<SignInError, MessageKey>;

/** Reads `#code=` or `#error=`. Null when the address carried neither. */
export function parseReturn(fragment: string): Returned {
  const values = new URLSearchParams(fragment.replace(/^#/, ''));
  const error = values.get('error');
  // Anybody can write an address, so a slug that is not known is never shown as it came.
  if (error) return { error: isSignInError(error) ? error : 'sign_in_failed' };
  const code = values.get('code');
  return code ? { code } : null;
}

/** The reason a route parameter holds, or null for anything else somebody wrote into the address. */
export function readSignInError(param: string | string[] | undefined): SignInError | null {
  return typeof param === 'string' && isSignInError(param) ? param : null;
}

function isSignInError(slug: string): slug is SignInError {
  return Object.hasOwn(errorMessages, slug);
}
