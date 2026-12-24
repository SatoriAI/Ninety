import { tabStorage } from '@/lib/tabStorage';

const KEY = 'ninety.sign-in';
// 43 characters in base64url, the shortest the API accepts.
const VERIFIER_BYTES = 32;

export function makeVerifier(): string {
  return base64Url(crypto.getRandomValues(new Uint8Array(VERIFIER_BYTES)));
}

/** The S256 challenge of a verifier. */
export async function challengeOf(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  return base64Url(new Uint8Array(digest));
}

export function keepVerifier(verifier: string): void {
  tabStorage.write(KEY, verifier);
}

/** Forgets it as well, because a sign-in is finished once or not at all. */
export function takeVerifier(): string | null {
  const verifier = tabStorage.read(KEY);
  tabStorage.remove(KEY);
  return verifier;
}

function base64Url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes))
    .replaceAll('+', '-')
    .replaceAll('/', '_')
    .replaceAll('=', '');
}
