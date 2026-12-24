import { expect, type Locator } from '@playwright/test';

import type { components } from '@/api/schema';
import { slugName } from '@/i18n/slugName';

type Schemas = components['schemas'];

const setLine = ({ role, reps, amrap, load }: Schemas['SetPlan']) => [
  slugName('setRole', role),
  amrap ? `${reps}+ reps (AMRAP)` : `${reps} ${reps === 1 ? 'rep' : 'reps'}`,
  `${load.weight.amount} ${load.weight.unit}`,
];

export async function expectTrainingMax(
  card: Locator,
  { weight, explanation }: Schemas['Explained'],
) {
  const amount = `Training max: ${weight.amount} ${weight.unit}`;
  await expect(card.getByText(amount, { exact: true })).toBeVisible();
  await expect(card.getByText(explanation, { exact: true })).toBeVisible();
}

/** Every string of a routine is on its card as the API wrote it, in its order. */
export async function expectRoutine(
  card: Locator,
  { exercises }: Schemas['RoutinePlan'],
  heading: string,
) {
  const sets = exercises.flatMap((exercise) => exercise.sets);
  await expect(card.getByRole('heading', { level: 2 })).toHaveText(heading);
  for (const { training_max } of exercises) await expectTrainingMax(card, training_max);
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
