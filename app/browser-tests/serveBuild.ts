import { existsSync } from 'node:fs';

import { preview } from 'vite';

/**
 * Serves an exported web build, and only that one: a port that is taken is an error, never a
 * reason to use what answers there. Returns the function that stops it.
 */
export async function serveBuild(directory: string, port: number): Promise<() => Promise<void>> {
  if (!existsSync(directory)) {
    throw new Error(`There is no web build in ${directory}. \`make test-app\` makes one first.`);
  }
  try {
    // Answers an unknown path with index.html, as the host of the web build has to.
    const server = await preview({
      configFile: false,
      build: { outDir: directory },
      preview: { host: '127.0.0.1', port, strictPort: true },
    });
    return () => server.close();
  } catch (error) {
    throw new Error(
      `The web build cannot be served on port ${port}, so nothing was tested. If another run or ` +
        'program holds the port, stop it or choose a port: `APP_TEST_PORT=<port> make test-app`.',
      { cause: error },
    );
  }
}
