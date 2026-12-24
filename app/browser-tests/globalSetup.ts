import { join, resolve } from 'node:path';

import { serveApp } from './serveApp';
import { testPort } from './testPort';

/**
 * The run holds the port itself. Playwright's `webServer` starts the tests as soon as anything
 * answers on the port, which can be another checkout that took it a moment earlier.
 */
export default async function globalSetup() {
  const app = resolve(__dirname, '..');
  const build = join(app, 'dist');
  const port = testPort(app, process.env.APP_TEST_PORT);
  const stop = await serveApp(build, port);
  console.log(`Testing ${build} on port ${port}`);
  return stop;
}
