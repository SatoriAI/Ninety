import { expect, test } from 'vitest';

import { testPort } from './testPort';

test('a checkout always gets the same port, in the documented range', () => {
  const port = testPort('/work/ninety', undefined);
  expect(testPort('/work/ninety', '')).toBe(port);
  expect(port).toBeGreaterThanOrEqual(20_000);
  expect(port).toBeLessThanOrEqual(29_999);
});

test('two checkouts get different ports', () => {
  expect(testPort('/work/ninety', undefined)).not.toBe(testPort('/work/other', undefined));
});

test('a port that is given wins over the one of the checkout', () => {
  expect(testPort('/work/ninety', '4321')).toBe(4321);
});

test.each(['http', '80', '65536', '4321.5', '1e4', '0x5000'])(
  '%s is refused as a port',
  (given) => {
    expect(() => testPort('/work/ninety', given)).toThrow('It has to be a port from 1024 to 65535');
  },
);

test('a port that Chromium refuses to open is refused before the run', () => {
  expect(() => testPort('/work/ninety', '6000')).toThrow('Chromium blocks');
});
