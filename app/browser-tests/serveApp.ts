import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';

const REPOSITORY_ROOT = resolve(__dirname, '../..');
const PYTHON = ['run', '--project', 'server', '--locked', 'python'];

/**
 * Serves an exported web build from the API of this checkout, as a deployment does, and only that
 * one: a port that is taken is an error, never a reason to use what answers there. Returns the
 * function that stops it.
 */
export async function serveApp(directory: string, port: number): Promise<() => Promise<void>> {
  if (!existsSync(directory)) {
    throw new Error(`There is no web build in ${directory}. \`make test-app\` makes one first.`);
  }
  const script = join(__dirname, 'serve_app.py');
  const server = spawn('uv', [...PYTHON, script, String(port), directory], {
    cwd: REPOSITORY_ROOT,
    env: { ...process.env, PYTHONPATH: REPOSITORY_ROOT },
    stdio: ['pipe', 'pipe', 'inherit'],
  });
  const exited = once(server, 'exit');
  // Printed by the process itself, so an answer from another program is never taken for it.
  const ready = await Promise.race([once(server.stdout, 'data'), exited.then(() => null)]);
  if (ready === null) {
    throw new Error(
      `The app cannot be served on port ${port}, so nothing was tested; the reason is above. ` +
        'Without a database, run `make db`. If another run or program holds the port, stop it or ' +
        'choose a port: `APP_TEST_PORT=<port> make test-app`.',
    );
  }
  return async () => {
    server.stdin.end();
    await exited;
  };
}
