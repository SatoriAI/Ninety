import { expect, type Page } from '@playwright/test';

import type { components } from '@/api/schema';

import { expectRoutine, expectTrainingMax } from './expectRoutine';

type Schemas = components['schemas'];

const card = (page: Page, name: string) => page.getByRole('article', { name, exact: true });

async function expectPosition(page: Page, name: string, position: Schemas['TrackPosition']) {
  const shown = card(page, name);
  await expect(shown).toContainText(`Cycle ${position.cycle}, week ${position.week}`);
  await expectTrainingMax(shown, position.training_max);
  for (const { amrap, missed } of position.results) {
    for (const quoted of [amrap, missed]) {
      if (!quoted) continue;
      const { weight, reps, prescribed_reps } = quoted;
      await expect(shown).toContainText(
        `${weight.amount} ${weight.unit}, ${reps} reps, ${prescribed_reps} planned`,
      );
    }
  }
}

/** Every weight, line and note of the effect is on the screen as the API wrote it. */
export async function expectEffect(page: Page, { tracks, routines }: Schemas['Effect']) {
  const both = [...tracks, ...routines];
  const cards = both.map(({ before }) => (before ? 2 : 1)).reduce((sum, one) => sum + one, 0);
  // What became of a routine in Hevy has a card of its own.
  const planned = page.getByRole('article', { name: /, (before|after|new)$|, (new )?routine/ });
  await expect(planned).toHaveCount(cards);
  for (const { before, after } of tracks) {
    const { name } = after;
    if (before) await expectPosition(page, `${name}, before`, before);
    await expectPosition(page, `${name}, ${before ? 'after' : 'new'}`, after);
  }
  for (const { name, before, after, replaces } of routines) {
    const [now, next] = [
      `${name}, routine before`,
      `${name}, ${replaces ? 'routine after' : 'new routine'}`,
    ];
    if (before) await expectRoutine(card(page, now), before, now);
    await expectRoutine(card(page, next), after, next);
  }
}
