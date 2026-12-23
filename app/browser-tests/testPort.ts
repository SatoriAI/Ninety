import { createHash } from 'node:crypto';

// Below the ports the operating system hands out on its own, which start at 32768 on Linux.
const FIRST_DERIVED_PORT = 20_000;
const DERIVED_PORTS = 10_000;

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
  if (!Number.isInteger(port) || port < 1024 || port > 65_535) {
    throw new Error(`APP_TEST_PORT is "${given}". It has to be a port from 1024 to 65535.`);
  }
  return port;
}
