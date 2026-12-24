import { expect, type Locator, type Page, type Route } from '@playwright/test';

import type { components } from '@/api/schema';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

import { test } from '../../../browser-tests/test';
import { METHODS, type Offer, type PreviewRequest } from './draft';
import { MOST_CHARACTERS } from './typedNumber';

type ProgramPreview = components['schemas']['ProgramPreview'];
type SetPlan = components['schemas']['SetPlan'];

const PREVIEW = '/api/v1/preview';
const PROGRAMS = '/api/v1/programs';
const LIFTS = ['Overhead press', 'Deadlift', 'Bench press', 'Squat'];

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true });
const field = (page: Page, lift: string, label: string) =>
  page.getByRole('textbox', { name: `${lift}: ${label}`, exact: true });
const trainingMax = (page: Page, lift: string, unit = 'kg') =>
  field(page, lift, t('preview.weight.direct', { unit }));
const repsOf = (page: Page, lift: string) => field(page, lift, t('preview.repsLabel'));
const option = (page: Page, group: string, name: string) =>
  page.getByRole('group', { name: group, exact: true }).getByRole('button', { name, exact: true });
const choose = (page: Page, group: string, name: string) => option(page, group, name).tap();
const kg = (amount: string) => ({ amount, unit: 'kg' }) as const;
const firstLift = (page: Page) => page.getByRole('group', { name: 'Overhead press', exact: true });
const top = async (element: Locator) => (await element.boundingBox())?.y ?? NaN;
const submit = (page: Page) => button(page, t('preview.submit')).tap();
const plan = (page: Page) => page.getByRole('article');

async function open(page: Page) {
  await page.goto('/preview');
  await expect(button(page, t('preview.submit'))).toBeEnabled();
}

async function enterTrainingMaxes(page: Page, typed: string, unit = 'kg') {
  for (const lift of LIFTS) await trainingMax(page, lift, unit).fill(typed);
}

/** The API's own answer, asked for without the app. */
async function askDirectly(
  page: Page,
  unit: 'kg' | 'lb',
  asked: Pick<PreviewRequest, 'training_maxes' | 'week'>,
): Promise<ProgramPreview> {
  const { items }: { items: Offer[] } = await (await page.request.get(PROGRAMS)).json();
  const preferences = items[0]?.defaults.find(({ bar }) => bar.unit === unit);
  const answer = await page.request.post(PREVIEW, {
    data: { program: '531', preferences, ...asked },
  });
  expect(answer.status()).toBe(200);
  return answer.json();
}

const setLine = ({ role, reps, amrap, load }: SetPlan) => [
  slugName('setRole', role),
  amrap ? `${reps}+ reps (AMRAP)` : `${reps} ${reps === 1 ? 'rep' : 'reps'}`,
  `${load.weight.amount} ${load.weight.unit}`,
];

/** Every string of the answer is on the screen as the API wrote it, in its order. */
async function expectPlan(page: Page, { routines }: ProgramPreview) {
  await expect(plan(page)).toHaveCount(routines.length);
  for (const [index, routine] of routines.entries()) {
    const card = plan(page).nth(index);
    const exercises = routine.exercises;
    const sets = exercises.flatMap((exercise) => exercise.sets);
    await expect(card.getByRole('heading', { level: 2 })).toHaveText(routine.name);
    for (const { training_max } of exercises) {
      const { amount, unit } = training_max.weight;
      await expect(
        card.getByText(`Training max: ${amount} ${unit}`, { exact: true }),
      ).toBeVisible();
      await expect(card.getByText(training_max.explanation, { exact: true })).toBeVisible();
    }
    const rows = card.getByRole('button');
    await expect(rows).toHaveText(sets.map((set) => setLine(set).join('')));
    for (const [position, { load }] of sets.entries()) {
      const line = card.getByText(load.explanation, { exact: true });
      const shown = await line.count();
      await expect(rows.nth(position)).toHaveAttribute('aria-expanded', 'false');
      await rows.nth(position).tap();
      await expect(rows.nth(position)).toHaveAttribute('aria-expanded', 'true');
      await expect(line).toHaveCount(shown + 1);
    }
    const notes = await card.getByRole('note').evaluateAll((all) => all.map((e) => e.textContent));
    expect(notes).toEqual(exercises.map(({ note }) => note.join('\n')));
  }
}

for (const [unit, week, weekLabel] of [
  ['kg', 1, 'Week 1'],
  ['lb', 3, 'Week 3'],
  ['lb', 4, 'Week 4 (deload)'],
] as const) {
  test(`the samples in ${unit} for week ${week} are what the API returns`, async ({ page }) => {
    await open(page);
    await choose(page, t('preview.unit'), unit);
    await choose(page, t('preview.weekLabel'), weekLabel);
    await button(page, t('preview.useSamples')).tap();
    const expected = await askDirectly(page, unit, { training_maxes: null, week });
    await expectPlan(page, expected);
    for (const { name, training_max } of expected.tracks) {
      await expect(trainingMax(page, name, unit)).toHaveValue(training_max.weight.amount);
    }
  });
}

test('a weight that arithmetic or a number type would change is printed as it came', async ({
  page,
}) => {
  let changed: ProgramPreview | undefined;
  await page.route(PREVIEW, async (route) => {
    const answer: ProgramPreview = await (await route.fetch()).json();
    let made = 0;
    const strange = () => `${(made += 1)}2345678901234567890.${made}0`;
    for (const { exercises } of answer.routines) {
      for (const exercise of exercises) {
        exercise.training_max.weight.amount = strange();
        for (const { load } of exercise.sets) {
          load.weight.amount = strange();
          load.explanation = `as the API says: ${strange()}  kg`;
        }
        exercise.note = [`  ${strange()}  kg`, '', 'last line '];
      }
    }
    changed = answer;
    await route.fulfill({ json: answer });
  });
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  await expect(plan(page)).toHaveCount(4);
  if (!changed) throw new Error('The API was not asked.');
  await expectPlan(page, changed);
  await expect(trainingMax(page, 'Squat')).toHaveValue(/^110$/);
});

test('each lift can be entered in each of the three ways', async ({ page }) => {
  await open(page);
  await choose(page, 'Deadlift', t('preview.method.tested_1rm'));
  await choose(page, 'Bench press', t('preview.method.estimated_1rm'));
  await trainingMax(page, 'Overhead press').fill('47,5');
  await field(page, 'Deadlift', t('preview.weight.tested_1rm', { unit: 'kg' })).fill('152.5');
  await field(page, 'Bench press', t('preview.weight.estimated_1rm', { unit: 'kg' })).fill('90');
  await trainingMax(page, 'Squat').fill('110');
  await repsOf(page, 'Bench press').fill('5');
  const asking = page.waitForRequest((request) => request.url().endsWith(PREVIEW));
  // From the keyboard, as a form is sent.
  await repsOf(page, 'Bench press').press('Enter');
  const training_maxes: PreviewRequest['training_maxes'] = {
    overhead_press: { method: 'direct', weight: kg('47.5') },
    deadlift: { method: 'tested_1rm', weight: kg('152.5') },
    bench_press: { method: 'estimated_1rm', weight: kg('90'), reps: 5 },
    squat: { method: 'direct', weight: kg('110') },
  };
  expect((await asking).postDataJSON()).toMatchObject({ training_maxes, week: 1 });
  await expectPlan(page, await askDirectly(page, 'kg', { training_maxes, week: 1 }));
});

test('a refusal of the API stands beside its field, and what was typed stays', async ({ page }) => {
  await open(page);
  await enterTrainingMaxes(page, '95');
  await trainingMax(page, 'Squat').fill('95,125');
  await submit(page);
  const sentence = 'A training max has at most 2 decimal places, not 95.125';
  await expect(trainingMax(page, 'Squat')).toHaveAccessibleDescription(sentence);
  await expect(trainingMax(page, 'Squat')).toHaveAttribute('aria-invalid', 'true');
  await expect(trainingMax(page, 'Deadlift')).toHaveAccessibleDescription('');
  await expect(page.getByRole('alert')).toHaveText([sentence, t('preview.refused')]);
  await expect(trainingMax(page, 'Squat')).toHaveValue('95,125');
  await expect(trainingMax(page, 'Deadlift')).toHaveValue('95');
  await expect(plan(page)).toHaveCount(0);

  await trainingMax(page, 'Squat').fill('95,12');
  await submit(page);
  await expect(plan(page)).toHaveCount(4);
  await expect(page.getByRole('alert')).toHaveCount(0);
});

for (const [way, recover] of [
  ['corrected and submitted', submit],
  ['given up for the samples', (page: Page) => button(page, t('preview.useSamples')).tap()],
] as const) {
  test(`a typing mistake that is ${way} leads to the plan`, async ({ page }) => {
    await open(page);
    await enterTrainingMaxes(page, '95');
    await trainingMax(page, 'Deadlift').fill('heavy');
    await trainingMax(page, 'Squat').fill('heavy');
    await submit(page);
    await expect(page.getByRole('alert')).toHaveCount(3);
    await expect(page.getByRole('status')).toHaveCount(0);
    if (way === 'corrected and submitted') {
      await trainingMax(page, 'Deadlift').fill('95');
      // What is still wrong stays marked.
      await expect(page.getByRole('alert')).toHaveText([
        t('preview.notAWeight'),
        t('preview.refused'),
      ]);
      await trainingMax(page, 'Squat').fill('95');
      await expect(page.getByRole('alert')).toHaveCount(0);
    }
    await recover(page);
    await expect(plan(page)).toHaveCount(4);
    await expect(page.getByRole('alert')).toHaveCount(0);
  });
}

for (const [reps, sentence] of [
  ['', t('preview.noReps')],
  ['5.5', t('preview.notReps')],
  ['9007199254740993', t('preview.tooLong')],
  ['0', 'Input should be greater than or equal to 1'],
] as const) {
  test(`reps typed as "${reps}" are refused beside the reps`, async ({ page }) => {
    await open(page);
    await enterTrainingMaxes(page, '95');
    await choose(page, 'Squat', t('preview.method.estimated_1rm'));
    await repsOf(page, 'Squat').fill(reps);
    await submit(page);
    await expect(repsOf(page, 'Squat')).toHaveAccessibleDescription(sentence);
    await expect(page.getByRole('alert')).toHaveText([sentence, t('preview.refused')]);
    await expect(repsOf(page, 'Squat')).toHaveValue(reps);

    // Without the field, nothing says any more that something is marked.
    await choose(page, 'Squat', t('preview.method.direct'));
    await expect(page.getByRole('alert')).toHaveCount(0);
    await choose(page, 'Squat', t('preview.method.estimated_1rm'));
    await expect(page.getByRole('alert')).toHaveCount(0);
  });
}

test('the most reps the app sends are quoted by the API as they were typed', async ({ page }) => {
  await open(page);
  await enterTrainingMaxes(page, '95');
  await choose(page, 'Squat', t('preview.method.estimated_1rm'));
  await repsOf(page, 'Squat').fill('9999');
  await submit(page);
  await expect(
    field(page, 'Squat', t('preview.weight.estimated_1rm', { unit: 'kg' })),
  ).toHaveAccessibleDescription(/from 9999 reps/);
});

for (const [what, change] of [
  ['method', (page: Page) => choose(page, 'Squat', t('preview.method.tested_1rm'))],
  ['number', (page: Page) => trainingMax(page, 'Squat').fill('300')],
] as const) {
  test(`a plan is gone when the ${what} it was made for changes`, async ({ page }) => {
    await open(page);
    await button(page, t('preview.useSamples')).tap();
    await expect(plan(page)).toHaveCount(4);
    await change(page);
    await expect(plan(page)).toHaveCount(0);
    await expect(page.getByRole('status')).toHaveText(t('preview.nothing'));
  });
}

for (const [what, group, choice, unit, week] of [
  ['unit', t('preview.unit'), 'lb', 'lb', 1],
  ['week', t('preview.weekLabel'), 'Week 3', 'kg', 3],
] as const) {
  test(`another ${what} asks again with the same numbers`, async ({ page }) => {
    await open(page);
    await enterTrainingMaxes(page, '95');
    await submit(page);
    await expect(plan(page)).toHaveCount(4);
    const { promise: held, resolve: release } = Promise.withResolvers<void>();
    await page.route(PREVIEW, async (route) => {
      await held;
      await route.continue();
    });
    await choose(page, group, choice);
    await expect(plan(page)).toHaveCount(0);
    await expect(page.getByRole('status')).toHaveText(t('preview.planning'));
    release();
    await expect(page.getByRole('status')).toHaveText(t('preview.planned'));
    // Whoever is choosing stays at the choice.
    await expect(option(page, group, choice)).toBeInViewport();
    await expect(page.getByRole('status')).not.toBeFocused();
    const weight = { amount: '95', unit };
    const tracks = ['overhead_press', 'deadlift', 'bench_press', 'squat'];
    const entries = tracks.map((track) => [track, { method: 'direct', weight }]);
    const training_maxes = Object.fromEntries(entries);
    await expectPlan(page, await askDirectly(page, unit, { training_maxes, week }));
  });

  test(`another ${what} without a connection leaves no plan and says why beside it`, async ({
    page,
  }) => {
    await open(page);
    await button(page, t('preview.useSamples')).tap();
    await expect(plan(page)).toHaveCount(4);
    await page.route(PREVIEW, (route) => route.abort());
    await choose(page, group, choice);
    await expect(page.getByRole('alert')).toHaveText([t('error.unreachable')]);
    await expect(plan(page)).toHaveCount(0);
    expect(await top(page.getByRole('alert'))).toBeGreaterThan(await top(button(page, 'Week 1')));
    expect(await top(page.getByRole('alert'))).toBeLessThan(await top(firstLift(page)));
  });
}

test('a choice that is made already keeps the plan and asks nothing', async ({ page }) => {
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  await expect(plan(page)).toHaveCount(4);
  let asked = 0;
  page.on('request', () => void (asked += 1));
  await choose(page, t('preview.weekLabel'), 'Week 1');
  await expect(plan(page)).toHaveCount(4);
  expect(asked).toBe(0);
});

test('another week without a plan asks nothing', async ({ page }) => {
  await open(page);
  await choose(page, t('preview.weekLabel'), 'Week 2');
  await expect(page.getByRole('status')).toHaveText(t('preview.nothing'));
  await expect(page.getByRole('alert')).toHaveCount(0);
});

test('another unit and week while the samples are on their way give the samples for both', async ({
  page,
}) => {
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(PREVIEW, async (route) => {
    await held;
    await route.continue();
  });
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  await choose(page, t('preview.unit'), 'lb');
  await choose(page, t('preview.weekLabel'), 'Week 2');
  release();
  await expectPlan(page, await askDirectly(page, 'lb', { training_maxes: null, week: 2 }));
  await expect(trainingMax(page, 'Squat', 'lb')).toHaveValue('240');
  await expect(option(page, t('preview.unit'), 'lb')).toHaveAttribute('aria-pressed', 'true');
  await expect(option(page, t('preview.weekLabel'), 'Week 2')).toHaveAttribute(
    'aria-pressed',
    'true',
  );
});

test('another unit under untouched samples gives the samples of that unit', async ({ page }) => {
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  await expect(plan(page)).toHaveCount(4);
  await choose(page, t('preview.unit'), 'lb');
  await expectPlan(page, await askDirectly(page, 'lb', { training_maxes: null, week: 1 }));
  await expect(trainingMax(page, 'Deadlift', 'lb')).toHaveValue('285');

  // Nor are they read as numbers of the other unit when the first try fails.
  await page.route(PREVIEW, (route) => route.abort());
  await choose(page, t('preview.unit'), 'kg');
  await expect(page.getByRole('alert')).toHaveText(t('error.unreachable'));
  await page.unroute(PREVIEW);
  await choose(page, t('preview.weekLabel'), 'Week 2');
  await expect(plan(page)).toHaveCount(4);
  await expect(trainingMax(page, 'Deadlift')).toHaveValue('130');
});

test('another unit after one sample was changed keeps every number as it stands', async ({
  page,
}) => {
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  await expect(plan(page)).toHaveCount(4);
  await trainingMax(page, 'Squat').fill('111');
  await submit(page);
  await expect(plan(page)).toHaveCount(4);
  await choose(page, t('preview.unit'), 'lb');
  await expect(page.getByText('TM 111 lb, entered directly').first()).toBeVisible();
  await expect(page.getByText('TM 130 lb, entered directly').first()).toBeVisible();
  await expect(trainingMax(page, 'Squat', 'lb')).toHaveValue('111');
  await expect(trainingMax(page, 'Deadlift', 'lb')).toHaveValue('130');
});

test('another week while a plan is on its way gives the plan of that week', async ({ page }) => {
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(PREVIEW, async (route) => {
    await held;
    await route.continue();
  });
  await open(page);
  await enterTrainingMaxes(page, '95');
  await submit(page);
  await choose(page, t('preview.weekLabel'), 'Week 2');
  release();
  await expect(plan(page)).toHaveCount(4);
  await expect(page.getByRole('heading', { name: 'Squat, week 2' })).toBeVisible();
});

test('the samples are offered on the first screen, before every choice', async ({ page }) => {
  await open(page);
  const samples = button(page, t('preview.useSamples'));
  await expect(samples).toBeInViewport({ ratio: 1 });
  expect(await top(samples)).toBeLessThan(await top(button(page, 'kg')));
});

for (const [name, ask] of [
  [t('preview.useSamples'), (page: Page) => button(page, t('preview.useSamples')).tap()],
  [
    t('preview.submit'),
    async (page: Page) => {
      await enterTrainingMaxes(page, '95');
      await submit(page);
    },
  ],
] as const) {
  test(`"${name}" leads to the plan, which is read once`, async ({ page }) => {
    await open(page);
    await ask(page);
    await expect(plan(page).first()).toBeInViewport({ ratio: 0.9 });
    const line = page.getByText(t('preview.planned'));
    expect(await top(line)).toBeGreaterThanOrEqual(0);
    expect(await top(line)).toBeLessThan(10);
    await expect(page.locator(':focus')).toHaveText(t('preview.planned'));
    // Focused, so not a live region as well.
    await expect(page.getByRole('status')).toHaveCount(0);
  });
}

test('why there are no samples is said beside their button', async ({ page }) => {
  await page.route(PREVIEW, (route) => route.abort());
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  expect(await top(page.getByRole('alert'))).toBeLessThan(await top(button(page, 'kg')));
});

test('after the samples, the refusal of a submission stands below the lifts', async ({ page }) => {
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  await expect(plan(page)).toHaveCount(4);
  await trainingMax(page, 'Squat').fill('heavy');
  await submit(page);
  const refusal = page.getByText(t('preview.refused'));
  expect(await top(refusal)).toBeGreaterThan(await top(button(page, t('preview.submit'))));
});

test('a refusal of the preferences or the week stands beside the choice that sent it', async ({
  page,
}) => {
  const fields = {
    'preferences.plates': ['has no 25'],
    week: ['is too late'],
    program: ['is gone'],
  };
  await page.route(PREVIEW, (route) =>
    route.fulfill({ status: 422, json: { detail: 'No.', codes: ['invalid_request'], fields } }),
  );
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  const group = (name: string) => page.getByRole('group', { name, exact: true });
  await expect(group(t('preview.unit'))).toHaveAccessibleDescription('has no 25');
  await expect(group(t('preview.weekLabel'))).toHaveAccessibleDescription('is too late');
  await expect(page.getByRole('alert')).toHaveText(['is gone', 'has no 25', 'is too late']);
});

test('what is not a number is refused in the app, with the bound of the API', async ({ page }) => {
  const asked: string[] = [];
  page.on('request', (request) => asked.push(new URL(request.url()).pathname));
  const longest = '9'.repeat(MOST_CHARACTERS);
  await open(page);
  await enterTrainingMaxes(page, '95');
  await trainingMax(page, 'Deadlift').fill('heavy');
  await trainingMax(page, 'Squat').fill(`${longest}9`);
  await submit(page);
  const notAWeight = t('preview.notAWeight');
  await expect(trainingMax(page, 'Deadlift')).toHaveAccessibleDescription(notAWeight);
  await expect(trainingMax(page, 'Squat')).toHaveAccessibleDescription(t('preview.tooLong'));
  await expect(trainingMax(page, 'Squat')).toHaveValue(`${longest}9`);
  expect(asked).not.toContain(PREVIEW);

  const training_maxes = {
    squat: { method: 'direct', weight: kg(`${longest}9`) },
    deadlift: { method: 'direct', weight: kg(longest) },
  };
  const { fields } = await (await page.request.post(PREVIEW, { data: { training_maxes } })).json();
  expect(fields['training_maxes.squat.direct.weight.amount']).toEqual([
    `has at most ${MOST_CHARACTERS} characters`,
  ]);
  expect(fields).not.toHaveProperty(['training_maxes.deadlift.direct.weight.amount']);
});

test('the rate limit is one calm sentence, and what was typed stays', async ({ page }) => {
  await open(page);
  await enterTrainingMaxes(page, '95');
  const tooMany = 'Too many requests. Try again in a minute.';
  await expect(async () => {
    // Again from the start when the minute of the limit turned in between.
    const status = async () => (await page.request.post(PREVIEW, { data: {} })).status();
    await expect.poll(status, { intervals: [0] }).toBe(429);
    await submit(page);
    await expect(page.getByRole('alert')).toHaveText([tooMany], { timeout: 2_000 });
  }).toPass();
  await expect(trainingMax(page, 'Squat')).toHaveValue('95');
});

for (const [failure, answer, sentence] of [
  ['no connection', (route: Route) => route.abort(), t('error.unreachable')],
  [
    'a body that is too large',
    (route: Route) =>
      route.fulfill({
        status: 413,
        json: {
          detail: 'The request body is too large.',
          codes: ['content_too_large'],
          fields: {},
        },
      }),
    'The request body is too large.',
  ],
] as const) {
  test(`${failure} is one sentence, and the same tap works afterwards`, async ({ page }) => {
    let asked = 0;
    await page.route(PREVIEW, async (route) => {
      asked += 1;
      await answer(route);
    });
    await open(page);
    await enterTrainingMaxes(page, '95');
    await submit(page);
    await expect(page.getByRole('alert')).toHaveText([sentence]);
    await expect(page.getByRole('status')).toHaveCount(0);
    expect(asked).toBe(1);
    await expect(trainingMax(page, 'Squat')).toHaveValue('95');
    await page.unroute(PREVIEW);
    await submit(page);
    await expect(plan(page)).toHaveCount(4);
  });
}

test('while a week is calculated nothing asks again', async ({ page }) => {
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  let asked = 0;
  await page.route(PREVIEW, async (route) => {
    asked += 1;
    await held;
    await route.continue();
  });
  await open(page);
  await expect(page.getByRole('status')).toHaveText(t('preview.nothing'));
  await enterTrainingMaxes(page, '95');
  await submit(page);
  await expect(page.getByRole('status')).toHaveText(t('preview.planning'));
  await expect(button(page, t('preview.submit'))).toBeDisabled();
  await expect(button(page, t('preview.useSamples'))).toBeDisabled();
  await button(page, t('preview.useSamples')).tap({ force: true });
  await trainingMax(page, 'Squat').press('Enter');
  release();
  await expect(plan(page)).toHaveCount(4);
  expect(asked).toBe(1);
});

test('an answer for numbers that changed meanwhile is not shown and changes nothing', async ({
  page,
}) => {
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(PREVIEW, async (route) => {
    await held;
    await route.continue();
  });
  await open(page);
  await button(page, t('preview.useSamples')).tap();
  await expect(page.getByRole('status')).toHaveText(t('preview.planning'));
  await enterTrainingMaxes(page, '95');
  const answered = page.waitForResponse((response) => response.url().endsWith(PREVIEW));
  release();
  await (await answered).finished();
  await expect(page.getByRole('status')).toHaveText(t('preview.nothing'));
  await expect(plan(page)).toHaveCount(0);
  await expect(trainingMax(page, 'Squat')).toHaveValue('95');
});

test('the list of programs waits, fails, can be asked for again and can be empty', async ({
  page,
}) => {
  // Never answered.
  await page.route(PROGRAMS, () => {});
  await page.goto('/preview');
  await expect(page.getByText(t('preview.loading'))).toBeVisible();
  const refusal = { detail: 'Too many requests.', codes: ['rate_limited'], fields: {} };
  await page.route(PROGRAMS, (route) => route.fulfill({ status: 429, json: refusal }));
  await page.reload();
  await expect(page.getByRole('alert')).toHaveText(refusal.detail);
  const { promise: held, resolve: release } = Promise.withResolvers<void>();
  await page.route(PROGRAMS, async (route) => {
    await held;
    await route.fulfill({ json: { items: [], next_cursor: null } });
  });
  await button(page, t('preview.tryAgain')).tap();
  // The wait takes the place of the button, so nobody asks twice.
  await expect(page.getByText(t('preview.loading'))).toBeVisible();
  await expect(button(page, t('preview.tryAgain'))).toHaveCount(0);
  release();
  await expect(page.getByText(t('preview.noPrograms'))).toBeVisible();
});

test('the sign-in screen leads to the preview, and the result leads to Hevy', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('link', { name: t('signIn.previewLink') }).tap();
  await expect(page).toHaveURL('/preview');
  await expect(page.getByRole('heading', { name: '5/3/1' })).toBeVisible();
  await button(page, t('preview.useSamples')).tap();
  await button(page, t('preview.signIn')).tap();
  await expect(page.getByRole('link', { name: 'Approve' })).toBeVisible();
});

test('a signed-in person previews too, and nothing in the account changes', async ({ page }) => {
  await page.goto('/sign-in');
  await button(page, t('signIn.continue')).tap();
  await page.getByRole('link', { name: 'Approve' }).tap();
  await expect(page.getByText(t('home.connected'))).toBeVisible();
  const writes: string[] = [];
  page.on('request', (request) => {
    if (request.method() !== 'GET') writes.push(new URL(request.url()).pathname);
  });
  await page.getByRole('link', { name: t('home.previewLink') }).tap();
  await button(page, t('preview.useSamples')).tap();
  await expect(plan(page)).toHaveCount(4);
  await expect(button(page, t('preview.signIn'))).toHaveCount(0);
  expect(writes).toEqual([PREVIEW]);
  await page.getByRole('link', { name: t('preview.homeLink') }).tap();
  await expect(page.getByText(t('home.connected'))).toBeVisible();
});

for (const width of [320, 390, 1280]) {
  test(`nothing is wider than a screen of ${width} pixels, and every control can be hit`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await open(page);
    await choose(page, 'Squat', t('preview.method.estimated_1rm'));
    await button(page, t('preview.useSamples')).tap();
    await expect(plan(page)).toHaveCount(4);
    const cards = await plan(page).evaluateAll((all) => all.map((e) => e.getBoundingClientRect()));
    for (const { left, right } of cards) {
      expect(left).toBeGreaterThanOrEqual(0);
      expect(right).toBeLessThanOrEqual(width);
    }
    expect(cards[0]?.top === cards[1]?.top).toBe(width === 1280);
    const controls = page.locator('button, input, [role="button"]');
    const boxes = await controls.evaluateAll((all) => all.map((e) => e.getBoundingClientRect()));
    expect(boxes.length).toBeGreaterThan(20);
    for (const { height, right } of boxes) {
      expect(height).toBeGreaterThanOrEqual(48);
      expect(right).toBeLessThanOrEqual(width);
    }
  });
}

test('a control reached with the keyboard is visibly focused and works', async ({ page }) => {
  await open(page);
  await trainingMax(page, 'Overhead press').focus();
  await page.keyboard.press('Shift+Tab');
  const lift = page.getByRole('group', { name: 'Overhead press' });
  const last = lift.getByRole('button', { name: t(`preview.method.${METHODS[2]}`) });
  await expect(last).toBeFocused();
  await expect(last).not.toHaveCSS('outline-style', 'none');
  await page.keyboard.press('Space');
  await expect(last).toHaveAttribute('aria-pressed', 'true');
});
