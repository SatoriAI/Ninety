import { expect, type Locator, type Page } from '@playwright/test';

async function centre(element: Locator) {
  const box = await element.boundingBox();
  if (!box) throw new Error('There is nothing to press.');
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

const clicks = (times: number, apart: number) => async (page: Page, element: Locator) => {
  const { x, y } = await centre(element);
  await page.mouse.move(x, y);
  for (let clickCount = 1; clickCount <= times; clickCount += 1) {
    await page.mouse.down({ clickCount });
    await page.mouse.up({ clickCount });
    if (apart > 0) await page.waitForTimeout(apart);
  }
};

const taps = (times: number, apart: number) => async (page: Page, element: Locator) => {
  const { x, y } = await centre(element);
  for (let done = 0; done < times; done += 1) {
    await page.touchscreen.tap(x, y);
    if (apart > 0) await page.waitForTimeout(apart);
  }
};

/** What one person does with one button in one go. */
export const GESTURES = [
  ['two clicks at once', clicks(2, 0)],
  ['two clicks 100 ms apart', clicks(2, 100)],
  ['two clicks 350 ms apart', clicks(2, 350)],
  ['a triple click', clicks(3, 60)],
  ['a double tap', taps(2, 0)],
  ['a double tap 120 ms apart', taps(2, 120)],
  ['a triple tap', taps(3, 60)],
] as const;

type Rectangle = { x: number; y: number; width: number; height: number };

export const overlap = (one: Rectangle, other: Rectangle) =>
  one.x < other.x + other.width &&
  other.x < one.x + one.width &&
  one.y < other.y + other.height &&
  other.y < one.y + one.height;

/** Everything on the page that can be pressed, links and fields included. */
export function controlsOf(page: Page): Promise<(Rectangle & { name: string })[]> {
  return page.locator('a, button, [role="button"], input').evaluateAll((every) =>
    every.map((one) => {
      const { x, y, width, height } = one.getBoundingClientRect();
      return { name: one.textContent ?? '', x, y, width, height };
    }),
  );
}

/** The button that acts stands where nothing could be pressed before, and the one that goes back under the hand. */
export async function expectApart(page: Page, first: Locator, keep: Locator, confirm: Locator) {
  await first.scrollIntoViewIfNeeded();
  const pressed = await first.boundingBox();
  const before = await controlsOf(page);
  await first.tap();
  const acts = await confirm.boundingBox();
  const goesBack = await keep.boundingBox();
  if (!pressed || !acts || !goesBack) throw new Error('A button of the two steps is missing.');
  expect(before.filter((box) => overlap(box, acts))).toEqual([]);
  expect(goesBack.y).toBe(pressed.y);
  expect(goesBack.height).toBe(pressed.height);
}
