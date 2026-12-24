import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { expect, onTestFinished, test } from 'vitest';

import { serveBuild } from './serveBuild';

test('a port that another checkout is served on is refused', async () => {
  const other = createServer();
  await new Promise<void>((resolve) => other.listen(0, '127.0.0.1', resolve));
  onTestFinished(() => void other.close());
  const build = await mkdtemp(join(tmpdir(), 'ninety-build-'));
  onTestFinished(() => rm(build, { recursive: true }));

  const { port } = other.address() as AddressInfo;
  await expect(serveBuild(build, port)).rejects.toThrow(`cannot be served on port ${port}`);
});

test('a checkout without a web build is told how to make one', async () => {
  await expect(serveBuild(join(tmpdir(), 'no-such-build'), 0)).rejects.toThrow('no web build');
});
