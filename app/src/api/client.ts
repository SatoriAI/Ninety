import createClient from 'openapi-fetch';

import { SupersededError, UnreachableError } from './errors';
import { isPageOfTheTab } from './restoredPages';
import type { paths } from './schema';
import { endSession, sessionToken } from './session';

// Expo inlines this exact expression into the bundle, so it cannot be read any other way.
export const api = createClient<paths>({ baseUrl: process.env.EXPO_PUBLIC_API_URL });

// Each platform's `fetch` fails with an error of its own, so the failure is named here, where it
// cannot be confused with an answer that arrived and could not be read.
api.use({ onError: ({ error }) => new UnreachableError(error) });

api.use({
  onRequest({ request }) {
    // About a session that is named, and that no page holds.
    if (request.headers.has('Authorization')) return;
    // The one gate: whatever began before this page slept ends here, a retry and the next request
    // of a chain too.
    if (!isPageOfTheTab()) throw new SupersededError();
    const token = sessionToken();
    if (token) request.headers.set('Authorization', bearer(token));
  },
  onResponse({ request, response }) {
    const token = sessionToken();
    // A late answer about an earlier session says nothing about this one.
    const isAboutThisSession = token && request.headers.get('Authorization') === bearer(token);
    if (response.status === 401 && isAboutThisSession) endSession();
  },
});

export function bearer(token: string): string {
  return `Bearer ${token}`;
}
