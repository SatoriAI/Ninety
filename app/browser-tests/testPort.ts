import { createHash } from 'node:crypto';

// Below the ports the operating system hands out on its own, which start at 32768 on Linux.
const FIRST_DERIVED_PORT = 20_000;
const DERIVED_PORTS = 10_000;

// Chromium answers ERR_UNSAFE_PORT on these. None is in the derived range.
const BLOCKED_PORTS = new Set([
  1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669,
  6679, 6697, 10080,
]);

/**
 * The port the browser tests serve a checkout's build on: `APP_TEST_PORT` when it is given, or
 * one between 20000 and 29999 that follows from where the checkout is.
 */
export function testPort(checkout: string, given: string | undefined): number {
  if (!given) {
    const digest = createHash('sha256').update(checkout).digest();
    return FIRST_DERIVED_PORT + (digest.readUInt32BE() % DERIVED_PORTS);
  }
  const port = Number(given);
  if (!/^[0-9]+$/.test(given) || port < 1024 || port > 65_535) {
    throw new Error(`APP_TEST_PORT is "${given}". It has to be a port from 1024 to 65535.`);
  }
  if (BLOCKED_PORTS.has(port)) {
    throw new Error(`APP_TEST_PORT is ${port}, a port that Chromium blocks. Choose another one.`);
  }
  return port;
}
