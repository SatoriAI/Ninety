import { tabStorage } from '@/lib/tabStorage';

const KEY = 'ninety.session';

let token = tabStorage.read(KEY);
let wasDeleted = false;
/** False when the tab could not take the token, which then lasts as long as the page. */
let isKept = true;
const listeners = new Set<() => void>();

/** The one place that holds the session token. Only the client reads it, to send it. */
export function sessionToken(): string | null {
  return token;
}

export function isSignedIn(): boolean {
  return token !== null;
}

export function startSession(issued: string): void {
  token = issued;
  wasDeleted = false;
  tabStorage.write(KEY, issued);
  isKept = tabStorage.read(KEY) === issued;
  notify();
}

/**
 * Whether this page holds the session that the tab holds, or neither holds one. Where the storage of
 * the tab cannot be used nobody can tell, and nobody else can have signed in through it either.
 */
export function isSessionOfTheTab(): boolean {
  return !isKept || !tabStorage.canRead() || token === tabStorage.read(KEY);
}

export function endSession(): void {
  // A page that slept in the browser's cache can hold an older one, and the tab's is not its own.
  if (token === tabStorage.read(KEY)) tabStorage.remove(KEY);
  token = null;
  isKept = true;
  notify();
}

/** The account of the session is gone, and the sign-in page says so until somebody signs in. */
export function endDeletedAccount(): void {
  wasDeleted = true;
  endSession();
}

export function wasAccountDeleted(): boolean {
  return wasDeleted;
}

export function onSessionChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

function notify(): void {
  for (const listener of listeners) listener();
}
