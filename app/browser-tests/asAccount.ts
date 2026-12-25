import { expect, type Page } from '@playwright/test';

import type { components } from '@/api/schema';

import { token } from './signIn';

type Schemas = components['schemas'];

/** Asks the API as the person who is signed in on the page, without the app. */
export async function askAsAccount(
  page: Page,
  method: 'GET' | 'POST',
  path: string,
  data?: object,
) {
  const headers = { Authorization: `Bearer ${await token(page)}` };
  return page.request.fetch(`/api/v1${path}`, { method, headers, data });
}

/** The preferences a new program starts from, one entry for each unit. */
export async function readDefaults(page: Page): Promise<Schemas['Preferences'][]> {
  const answer = await page.request.get('/api/v1/programs');
  const { items }: Schemas['ProgramOfferPage'] = await answer.json();
  return items[0]?.defaults ?? [];
}

/** A new program from the samples, as a proposal of the person who is signed in. */
export async function proposeSamples(
  page: Page,
  preferences?: Schemas['Preferences'],
): Promise<Schemas['Proposal']> {
  const [first] = preferences ? [preferences] : await readDefaults(page);
  const data = { program: '531', preferences: first, training_maxes: null };
  const answer = await askAsAccount(page, 'POST', '/program', data);
  expect(answer.status()).toBe(201);
  return answer.json();
}

type Mood = 'fine' | 'silent' | 'refuses' | 'signed_out';
type Moods = {
  reads?: Mood;
  writes?: Mood;
  spares?: number;
  most_routines?: number;
  seconds?: number;
  renames?: boolean;
};

/** What the stand-in for Hevy does with this account from now on; `movable_hevy.py` explains it. */
export async function moveHevy(page: Page, moods: Moods) {
  const headers = { Authorization: `Bearer ${await token(page)}` };
  const answer = await page.request.post('/stub/hevy/moods', { headers, data: moods });
  expect(answer.status()).toBe(204);
}

/** Accepts without the app, as another tab or the server itself would. */
export async function acceptDirectly(page: Page, id: string): Promise<Schemas['Proposal']> {
  const answer = await askAsAccount(page, 'POST', `/proposals/${id}/accept`);
  expect(answer.status()).toBe(200);
  return answer.json();
}

/** Skips the week of a lift, as a proposal. It needs a program. */
export async function proposeSkip(page: Page, track: string): Promise<Schemas['Proposal']> {
  const answer = await askAsAccount(page, 'POST', `/program/tracks/${track}/skip`);
  expect(answer.status()).toBe(201);
  return answer.json();
}
