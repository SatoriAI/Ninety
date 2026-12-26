import { takeReturnedFragment } from '@/features/sign-in/returnedFragment';
import { tabStorage } from '@/lib/tabStorage';

const KEY = 'ninety.connect';

/**
 * The handle of the request to decide: the one the browser has just arrived with, or the one it had
 * before it went to Hevy to sign in. It is a secret, so it is kept in this tab and shown nowhere.
 */
export function arriveWithRequest(): string | null {
  const arrived = new URLSearchParams(takeReturnedFragment().replace(/^#/, '')).get('request');
  // Also when it is empty: the one before is not what this address is about.
  if (arrived !== null) tabStorage.remove(KEY);
  if (arrived) keepRequest(arrived);
  return tabStorage.read(KEY);
}

export function hasKeptRequest(): boolean {
  return Boolean(tabStorage.read(KEY));
}

export function keepRequest(request: string): void {
  tabStorage.write(KEY, request);
}

/**
 * Only the one that is meant. A page that the browser shows again can be about an older request than
 * the one the tab keeps by now.
 */
export function forgetRequest(request: string): void {
  if (tabStorage.read(KEY) === request) tabStorage.remove(KEY);
}

/** After the API decided nothing, unless another request has come since. */
export function giveBackRequest(request: string): void {
  if (!hasKeptRequest()) keepRequest(request);
}
