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
  if (arrived !== null) forgetRequest();
  if (arrived) keepRequest(arrived);
  return tabStorage.read(KEY);
}

export function hasKeptRequest(): boolean {
  return Boolean(tabStorage.read(KEY));
}

export function keepRequest(request: string): void {
  tabStorage.write(KEY, request);
}

export function forgetRequest(): void {
  tabStorage.remove(KEY);
}

/** Forgets it as well, so that whoever asks next has nothing to decide with. */
export function takeRequest(): string | null {
  const request = tabStorage.read(KEY);
  forgetRequest();
  return request;
}
