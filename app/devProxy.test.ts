import { once } from 'node:events';
import { readFile } from 'node:fs/promises';
import {
  createServer,
  request,
  type IncomingMessage,
  type OutgoingHttpHeader,
  type OutgoingHttpHeaders,
  type RequestListener,
} from 'node:http';
import type { AddressInfo, Socket } from 'node:net';
import { join } from 'node:path';
import { text } from 'node:stream/consumers';

import { expect, onTestFinished, test, vi } from 'vitest';

import { API, forwardToApi } from './devProxy';
import metroConfig from './metro.config';

async function listen(answer: RequestListener, peer = '127.0.0.1'): Promise<number> {
  const server = createServer(answer).listen(0, '127.0.0.1');
  server.on('connection', (socket) => {
    Object.defineProperty(socket, 'remoteAddress', { value: peer });
  });
  await once(server, 'listening');
  onTestFinished(() => void server.close());
  return (server.address() as AddressInfo).port;
}

const metro: RequestListener = (_, res) => void res.end('metro');

/** The proxy in front of an API of the test's own, as a request from `peer` meets it. */
async function proxyTo(answer: RequestListener, peer = '127.0.0.1') {
  const api = vi.fn<RequestListener>(answer);
  const forwarding = forwardToApi(metro, { ...API, port: await listen(api) });
  return { api, port: await listen(forwarding, peer) };
}

async function ask(port: number, path: string, host = 'localhost:8081', body?: string) {
  const method = body === undefined ? 'GET' : 'POST';
  const asked = request({ host: '127.0.0.1', port, path, method, headers: { host }, agent: false });
  asked.end(body);
  const [answer] = (await once(asked, 'response')) as [IncomingMessage];
  return { status: answer.statusCode, headers: answer.headers, body: text(answer) };
}

const echo: RequestListener = async (req, res) => {
  const body = await text(req);
  res.writeHead(201, { 'x-from': 'api' }).end(`${req.method} ${req.url} ${body}`);
};

test.each(['/api/v1/sign-ins', '/stub/hevy/consent?state=a', '/health', '/health?a=b'])(
  '%s is answered by the API',
  async (path) => {
    const { port } = await proxyTo(echo);
    const answer = await ask(port, path, 'localhost:8081', 'sent');
    expect(answer).toMatchObject({ status: 201, headers: { 'x-from': 'api' } });
    expect(await answer.body).toBe(`POST ${path} sent`);
  },
);

test.each(['/', '/sign-in/return', '/apis', '/healthy', '/a/api/v1/session'])(
  '%s is not forwarded',
  async (path) => {
    const { api, port } = await proxyTo(echo);
    expect(await (await ask(port, path)).body).toBe('metro');
    expect(api).not.toHaveBeenCalled();
  },
);

test.each(['127.0.0.1', '::ffff:127.0.0.1', '::1'])('a browser at %s is served', async (peer) => {
  const { port } = await proxyTo(echo, peer);
  expect(await ask(port, '/health')).toMatchObject({ status: 201 });
});

test.each(['192.168.1.20', '::ffff:192.168.1.20', 'fe80::1', '2001:db8::1:127.0.0.1'])(
  'another machine is refused, whatever host it names: %s',
  async (peer) => {
    const { api, port } = await proxyTo(echo, peer);
    expect(await ask(port, '/health')).toMatchObject({ status: 403 });
    expect(api).not.toHaveBeenCalled();
  },
);

test.each(['localhost', 'LOCALHOST:8081', '127.0.0.1:8081', '[::1]:8081'])(
  'the host %s names this machine',
  async (host) => {
    const { port } = await proxyTo(echo);
    expect(await ask(port, '/health', host)).toMatchObject({ status: 201 });
  },
);

test.each([
  'evil.test',
  'evil-localhost',
  'evil.test@127.0.0.1:8081',
  'localhost.evil.test',
  'evil.test:8081',
  '192.168.1.20:8081',
])('a request for the host "%s" is refused', async (host) => {
  const { api, port } = await proxyTo(echo);
  expect(await ask(port, '/health', host)).toMatchObject({ status: 403 });
  expect(api).not.toHaveBeenCalled();
});

test('an API that is not running is a 502', async () => {
  const { port } = await proxyTo((req) => void req.socket.destroy());
  expect(await ask(port, '/health')).toMatchObject({ status: 502 });
});

test.each([
  ['closes the connection', (socket: Socket) => void socket.destroy()],
  ['resets the connection', (socket: Socket) => void socket.resetAndDestroy()],
  ['sends what is not HTTP', (socket: Socket) => void socket.end('not a chunk\r\n')],
])('an API that %s halfway cuts the answer, and the proxy goes on', async (_, fail) => {
  const connection = Promise.withResolvers<Socket>();
  const { port } = await proxyTo((req, res) => {
    if (req.url === '/health') return void res.end('ok');
    res.write('half');
    connection.resolve(req.socket);
  });
  const answer = await ask(port, '/api/v1/session');
  expect(answer.status).toBe(200);
  fail(await connection.promise);
  await expect(answer.body).rejects.toThrow('aborted');
  expect(await (await ask(port, '/health')).body).toBe('ok');
});

test.each([
  ['resets the connection', (socket: Socket) => void socket.resetAndDestroy()],
  ['sends what is not HTTP', (socket: Socket) => void socket.end('not a chunk\r\n')],
])('an API that %s while it is still being asked gets no second answer', async (_, fail) => {
  const connection = Promise.withResolvers<Socket>();
  const forwarding = forwardToApi(metro, {
    ...API,
    port: await listen((req, res) => {
      res.write('half');
      connection.resolve(req.socket);
    }),
  });
  const statuses: number[] = [];
  const port = await listen((req, res) => {
    const writeHead = res.writeHead.bind(res);
    vi.spyOn(res, 'writeHead').mockImplementation(
      (status: number, headers?: OutgoingHttpHeaders | OutgoingHttpHeader[]) => {
        statuses.push(status);
        // A second head throws in Node, and with nobody to catch it ends `npm start`.
        return res.headersSent ? res : writeHead(status, headers);
      },
    );
    forwarding(req, res);
  });
  const headers = { host: 'localhost' };
  const asked = request({ port, path: '/api/a', method: 'POST', headers, agent: false });
  asked.on('error', () => {});
  asked.write('the first part of a longer body');
  const [answer] = (await once(asked, 'response')) as [IncomingMessage];
  const body = text(answer);
  fail(await connection.promise);
  await expect(body).rejects.toThrow('aborted');
  expect(statuses).toEqual([200]);
});

test('`npm start` guards the API with this proxy', async () => {
  // Expo's type also allows other kinds of server, and asks for one that this does not use.
  const enhance = metroConfig.server.enhanceMiddleware as unknown as typeof forwardToApi;
  const port = await listen(enhance(metro));
  expect(await ask(port, '/api/v1/session', 'evil.test')).toMatchObject({ status: 403 });
  expect(await (await ask(port, '/', 'evil.test')).body).toBe('metro');
});

test('the proxy asks where `make dev` listens', async () => {
  const makefile = await readFile(join(__dirname, '../Makefile'), 'utf8');
  expect(API).toEqual({ host: '127.0.0.1', port: Number(/--port (\d+)/.exec(makefile)?.[1]) });
});
