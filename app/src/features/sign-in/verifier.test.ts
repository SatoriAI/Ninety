import { afterEach, beforeEach, expect, test, vi } from 'vitest';

import { challengeOf, keepVerifier, makeVerifier, takeVerifier } from './verifier';

beforeEach(() => {
  const values = new Map<string, string>();
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
    removeItem: (key: string) => void values.delete(key),
  });
});

afterEach(() => void vi.unstubAllGlobals());

test('the challenge is the one RFC 7636 gives for its example verifier', async () => {
  const challenge = await challengeOf('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk');
  expect(challenge).toBe('E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM');
});

test('a verifier has the form the API accepts and is new every time', () => {
  const verifiers = Array.from({ length: 100 }, makeVerifier);
  for (const verifier of verifiers) expect(verifier).toMatch(/^[A-Za-z0-9._~-]{43,128}$/);
  expect(new Set(verifiers).size).toBe(100);
});

test('a kept verifier can be taken once', () => {
  keepVerifier('kept');
  expect(takeVerifier()).toBe('kept');
  expect(takeVerifier()).toBeNull();
});
