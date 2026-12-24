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
