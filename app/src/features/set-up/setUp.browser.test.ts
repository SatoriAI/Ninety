import { expect, type Page } from '@playwright/test';

import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

import { askAsAccount, proposeSamples } from '../../../browser-tests/asAccount';
import { signIn, token } from '../../../browser-tests/signIn';
import { test } from '../../../browser-tests/test';

const LIFTS = ['Overhead press', 'Deadlift', 'Bench press', 'Squat'];
const PROGRAM = '/api/v1/program';

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const field = (page: Page, lift: string, label: string) =>
  page.getByRole('textbox', { name: `${lift}: ${label}`, exact: true });
const trainingMax = (page: Page, lift: string, unit = 'kg') =>
  field(page, lift, t('preview.weight.direct', { unit }));
const choose = (page: Page, group: string, name: string) =>
  page
    .getByRole('group', { name: group, exact: true })
    .getByRole('button', { name, exact: true })
    .tap();
const submit = (page: Page) => button(page, t('setUp.submit')).tap();
const kept = (page: Page) => page.evaluate(() => sessionStorage.getItem('ninety.draft'));

async function open(page: Page, user: string) {
  await signIn(page, user);
  await page.getByRole('button', { name: t('home.setUp') }).tap();
  await expect(button(page, t('setUp.submit'))).toBeEnabled();
}

async function enter(page: Page, typed: string) {
  for (const lift of LIFTS) await trainingMax(page, lift).fill(typed);
}

test('typed numbers become a proposal, sent as they were typed', async ({ page }) => {
  await open(page, 'sets-up');
  await expect(page.getByRole('group', { name: t('preview.weekLabel') })).toHaveCount(0);
  await expect(page.getByText(t('setUp.demo'))).toHaveCount(0);
  await enter(page, '95,50');
  await choose(page, 'Deadlift', t('preview.method.tested_1rm'));
  await choose(page, 'Bench press', t('preview.method.estimated_1rm'));
  await field(page, 'Bench press', t('preview.repsLabel')).fill('5');
  const asking = page.waitForRequest((request) => request.method() === 'POST');
  await submit(page);
  const weight = { amount: '95.50', unit: 'kg' };
  const sent = (await asking).postDataJSON();
  expect(Object.keys(sent).toSorted()).toEqual(['preferences', 'program', 'training_maxes']);
  expect(sent.training_maxes).toEqual({
    overhead_press: { method: 'direct', weight },
    deadlift: { method: 'tested_1rm', weight },
    bench_press: { method: 'estimated_1rm', weight, reps: 5 },
    squat: { method: 'direct', weight },
  });
  await expect(page).toHaveURL(/\/proposals\/\d+$/);
  await expect(page.getByRole('heading', { name: 'New program' })).toBeVisible();
  // The finished form is not in history any more.
  await page.goBack();
  await expect(page).toHaveURL('/');
  await expect(page.getByRole('link', { name: /^New program: Waiting/ })).toHaveCount(1);
});

test('samples make a demo program, and the screen says so before they are sent', async ({
  page,
}) => {
  await open(page, 'sets-up-samples');
  await button(page, t('preview.useSamples')).tap();
  await expect(page.getByText(t('setUp.demo'))).toBeVisible();
  await expect(trainingMax(page, 'Deadlift')).toHaveValue('130');
  await choose(page, t('preview.unit'), 'lb');
  await expect(trainingMax(page, 'Deadlift', 'lb')).toHaveValue('285');
  const asking = page.waitForRequest((request) => request.url().endsWith(PROGRAM));
  await submit(page);
  expect((await asking).postDataJSON()).toMatchObject({
    training_maxes: null,
    preferences: { bar: { unit: 'lb' } },
  });
  await expect(page.getByRole('heading', { name: 'New program' })).toBeVisible();
});

test('a sample that was changed makes the numbers typed ones', async ({ page }) => {
  await open(page, 'changes-a-sample');
  await button(page, t('preview.useSamples')).tap();
  await expect(trainingMax(page, 'Squat')).toHaveValue('110');
  await trainingMax(page, 'Squat').fill('111');
  await expect(page.getByText(t('setUp.demo'))).toHaveCount(0);
  const asking = page.waitForRequest((request) => request.url().endsWith(PROGRAM));
  await submit(page);
  const { training_maxes } = (await asking).postDataJSON();
  expect(training_maxes.squat).toEqual({ method: 'direct', weight: { amount: '111', unit: 'kg' } });
});

test('numbers typed in the preview are in the form after signing in, until they are used', async ({
  page,
}) => {
  await page.goto('/preview');
  await choose(page, t('preview.unit'), 'lb');
  await trainingMax(page, 'Squat', 'lb').fill('285,5');
  await choose(page, 'Deadlift', t('preview.method.estimated_1rm'));
  await field(page, 'Deadlift', t('preview.repsLabel')).fill('6');
  await open(page, 'carries-over');
  await expect(trainingMax(page, 'Squat', 'lb')).toHaveValue('285,5');
  await expect(field(page, 'Deadlift', t('preview.repsLabel'))).toHaveValue('6');
  for (const lift of ['Overhead press', 'Bench press'])
    await trainingMax(page, lift, 'lb').fill('150');
  await field(page, 'Deadlift', t('preview.weight.estimated_1rm', { unit: 'lb' })).fill('300');
  expect(await kept(page)).toContain('285,5');
  await submit(page);
  await expect(page).toHaveURL(/\/proposals\//);
  expect(await kept(page)).toBeNull();
  expect(await page.evaluate(() => ({ ...localStorage }))).toEqual({});
});

test('samples looked at in the preview are not carried over', async ({ page }) => {
  await page.goto('/preview');
  await trainingMax(page, 'Squat').fill('95');
  await button(page, t('preview.useSamples')).tap();
  await expect(trainingMax(page, 'Squat')).toHaveValue('110');
  await open(page, 'saw-samples');
  await expect(trainingMax(page, 'Squat')).toHaveValue('');
});

test('signing out forgets the numbers, and a session that ended keeps them', async ({ page }) => {
  await open(page, 'forgets');
  await enter(page, '95');
  const headers = { Authorization: `Bearer ${await token(page)}` };
  expect((await page.request.delete('/api/v1/session', { headers })).status()).toBe(204);
  await submit(page);
  await expect(page).toHaveURL('/sign-in');
  await open(page, 'forgets');
  await expect(trainingMax(page, 'Squat')).toHaveValue('95');
  await page.getByRole('link', { name: t('setUp.homeLink') }).tap();
  await button(page, t('home.signOut')).tap();
  await expect(page).toHaveURL('/sign-in');
  expect(await kept(page)).toBeNull();
});

test('refusals stand beside their fields, and nothing typed is lost', async ({ page }) => {
  await open(page, 'is-refused');
  await enter(page, '95');
  await trainingMax(page, 'Squat').fill('heavy');
  await submit(page);
  await expect(trainingMax(page, 'Squat')).toHaveAccessibleDescription(t('preview.notAWeight'));
  await trainingMax(page, 'Squat').fill('95,125');
  await expect(page.getByRole('alert')).toHaveCount(0);
  await submit(page);
  const sentence = 'A training max has at most 2 decimal places, not 95.125';
  await expect(trainingMax(page, 'Squat')).toHaveAccessibleDescription(sentence);
  await expect(page.getByRole('alert')).toHaveText([sentence, t('preview.refused')]);
  await trainingMax(page, 'Squat').fill('95');
  await page.route(PROGRAM, (route) => route.abort());
  await submit(page);
  await expect(page.getByRole('alert')).toHaveText([t('error.unreachable')]);
  await expect(trainingMax(page, 'Squat')).toHaveValue('95');
  await page.unroute(PROGRAM);
  await submit(page);
  await expect(page).toHaveURL(/\/proposals\//);
});

test('a proposal that waits already is named and linked, and what was typed stays', async ({
  page,
}) => {
  await open(page, 'conflicts');
  const { id } = await proposeSamples(page);
  await enter(page, '95');
  await submit(page);
  await expect(page.getByRole('alert')).toHaveText([
    'Another proposal for this lift waits for a decision. Accept or reject it first.',
  ]);
  await expect(trainingMax(page, 'Squat')).toHaveValue('95');
  await page.getByRole('link', { name: /^New program: Waiting/ }).tap();
  await expect(page).toHaveURL(`/proposals/${id}`);
});

test("an assistant's proposal is not among those that hold a lift", async ({ page }) => {
  await open(page, 'conflicts-with-one');
  const own = await proposeSamples(page);
  const items = [{ ...own, id: '1', origin: 'assistant', kind: 'skip' }, own];
  await page.route('/api/v1/proposals?**', (route) =>
    route.fulfill({ json: { items, next_cursor: null } }),
  );
  await enter(page, '95');
  await submit(page);
  await expect(page.getByRole('link', { name: /^New program/ })).toHaveCount(1);
  await expect(page.getByRole('link', { name: /^Skip a week/ })).toHaveCount(0);
});

test('while a proposal is prepared, nothing asks for another', async ({ page }) => {
  await open(page, 'waits');
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  let asked = 0;
  await page.route(PROGRAM, async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    asked += 1;
    await held;
    return route.continue();
  });
  await enter(page, '95');
  await submit(page);
  await expect(button(page, t('setUp.submit'))).toBeDisabled();
  await expect(button(page, t('preview.useSamples'))).toBeDisabled();
  await trainingMax(page, 'Squat').press('Enter');
  release();
  await expect(page).toHaveURL(/\/proposals\//);
  expect(asked).toBe(1);
  const answer = await askAsAccount(page, 'GET', '/proposals');
  const list: components['schemas']['ProposalPage'] = await answer.json();
  expect(list.items).toHaveLength(1);
});
