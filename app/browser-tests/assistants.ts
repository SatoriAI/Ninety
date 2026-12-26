import { expect, type Page } from '@playwright/test';

import type { components } from '@/api/schema';

import { token } from './signIn';

type Schemas = components['schemas'];

/** What `stored_requests.py` proves the exchange of a code with. */
const VERIFIER = 'v'.repeat(43);

/** An assistant whose document and whose redirect address are on two hosts. */
export const HOSTED = {
  client_name: 'Notebook helper',
  client_id: 'https://assistant.test/oauth/client.json',
  redirect_uri: 'https://callback.test/done?from=ninety',
  state: 'a state & more',
  scopes: ['ninety:read', 'ninety:propose'],
};

/** A program on the device of the person, which waits on a port of its own. */
export const LOOPBACK = {
  ...HOSTED,
  client_name: 'Terminal helper',
  redirect_uri: 'http://127.0.0.1:43217/callback',
};

type Asked = Omit<typeof HOSTED, 'state'> & { state?: string; minutes_ago?: number };

/** Stores a request as the authorization endpoint does, and returns its handle. */
export async function storeRequest(page: Page, asked: Asked = HOSTED): Promise<string> {
  const answer = await page.request.post('/stub/assistants/requests', { data: asked });
  expect(answer.status()).toBe(200);
  return (await answer.json()).request;
}

/** Connects an assistant to the account on the page, without the app. */
export async function connectDirectly(page: Page, asked: Asked = HOSTED) {
  const headers = { Authorization: `Bearer ${await token(page)}` };
  const answer = await page.request.post('/stub/assistants', { headers, data: asked });
  expect(answer.status()).toBe(204);
}

export async function readAssistants(page: Page): Promise<Schemas['Assistant'][]> {
  const headers = { Authorization: `Bearer ${await token(page)}` };
  const answer = await page.request.get('/api/v1/assistants?limit=100', { headers });
  const { items }: Schemas['AssistantPage'] = await answer.json();
  return items;
}

/** What the assistant does with the code its address was opened with. */
export async function exchangeCode(page: Page, code: string, asked: Asked) {
  const { client_id, redirect_uri } = asked;
  const form = {
    grant_type: 'authorization_code',
    code,
    code_verifier: VERIFIER,
    client_id,
    redirect_uri,
  };
  expect((await page.request.post('/oauth/token', { form })).status()).toBe(200);
}

/** Answers for the assistant's address, and lists each address it was opened with. */
export async function answerFor(page: Page, asked: Asked): Promise<string[]> {
  const opened: string[] = [];
  // With an icon of its own, or the browser would ask the host for one.
  const body = '<link rel="icon" href="data:,"><h1>Back at the assistant</h1>';
  await page.route(`${new URL(asked.redirect_uri).origin}/**`, async (route) => {
    opened.push(route.request().url());
    await route.fulfill({ contentType: 'text/html', body });
  });
  return opened;
}
