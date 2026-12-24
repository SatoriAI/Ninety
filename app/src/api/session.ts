import { tabStorage } from '@/lib/tabStorage';

const KEY = 'ninety.session';

let token = tabStorage.read(KEY);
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
  tabStorage.write(KEY, issued);
  notify();
}

export function endSession(): void {
  token = null;
  tabStorage.remove(KEY);
  notify();
}

export function onSessionChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

function notify(): void {
  for (const listener of listeners) listener();
}
