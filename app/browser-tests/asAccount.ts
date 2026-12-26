import { expect, type Page } from '@playwright/test';

import type { components } from '@/api/schema';

import { token } from './signIn';

type Schemas = components['schemas'];

/** Asks the API as the person who is signed in on the page, without the app. */
export async function askAsAccount(
  page: Page,
  method: 'GET' | 'POST' | 'PUT',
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

/** An account whose program is accepted and written. Returns the change that made it. */
export async function startProgram(page: Page): Promise<string> {
  const { change_id } = await acceptDirectly(page, (await proposeSamples(page)).id);
  return change_id ?? '';
}

/** A skipped week that is accepted, which is a change that can be undone. Returns its ID. */
export async function acceptSkip(page: Page, track: string): Promise<string> {
  const { change_id } = await acceptDirectly(page, (await proposeSkip(page, track)).id);
  return change_id ?? '';
}

/** Undoes without the app, as another tab would. */
export async function undoDirectly(page: Page, id: string): Promise<Schemas['Change']> {
  const answer = await askAsAccount(page, 'POST', `/changes/${id}/undo`);
  expect(answer.status()).toBe(201);
  return answer.json();
}

export async function readChange(page: Page, id: string): Promise<Schemas['Change']> {
  return (await askAsAccount(page, 'GET', `/changes/${id}`)).json();
}

/** What the stand-in holds: each routine of the account by its title, with the weights of its sets. */
export async function readHevy(page: Page): Promise<Record<string, string[]>> {
  const headers = { Authorization: `Bearer ${await token(page)}` };
  const answer = await page.request.get('/stub/hevy/routines', { headers });
  expect(answer.status()).toBe(200);
  return answer.json();
}

export async function readSettings(page: Page): Promise<Schemas['Settings']> {
  return (await askAsAccount(page, 'GET', '/settings')).json();
}

/** Changes switches without the app, as another tab would. The others stay as they are. */
export async function setDirectly(page: Page, changed: Partial<Schemas['Settings']>) {
  const data = { ...(await readSettings(page)), ...changed };
  expect((await askAsAccount(page, 'PUT', '/settings', data)).status()).toBe(200);
}

type Trained = {
  lift: string;
  logged?: 'as_planned' | 'missed_reps' | 'one_set' | 'too_light';
  freely?: boolean;
  before_program?: boolean;
};

/** Finishes a workout in the stand-in for Hevy, which tells Ninety nothing about it. */
export async function trainUnseen(page: Page, trained: Trained) {
  const headers = { Authorization: `Bearer ${await token(page)}` };
  const logged = await page.request.post('/stub/hevy/workouts', { headers, data: trained });
  expect(logged.status()).toBe(204);
}

/** Finishes a workout in the stand-in for Hevy, and has Ninety find it as the worker would. */
export async function train(page: Page, trained: Trained): Promise<Schemas['Workout']> {
  await trainUnseen(page, trained);
  const answer = await askAsAccount(page, 'POST', '/recalculations', { workout_id: null });
  expect(answer.status()).toBe(200);
  const { workouts }: Schemas['Recalculation'] = await answer.json();
  const [workout] = workouts;
  if (!workout) throw new Error('Ninety found no new workout.');
  return workout;
}

export async function simulate(
  page: Page,
  track: string,
  result: Schemas['SimulatedResult'],
): Promise<Schemas['Workout']> {
  const answer = await askAsAccount(page, 'POST', '/demo/workouts', { track, result });
  expect(answer.status()).toBe(201);
  return answer.json();
}
