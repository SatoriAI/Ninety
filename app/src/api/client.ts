import createClient from 'openapi-fetch';

import { UnreachableError } from './errors';
import type { paths } from './schema';

// Expo inlines this exact expression into the bundle, so it cannot be read any other way.
export const api = createClient<paths>({ baseUrl: process.env.EXPO_PUBLIC_API_URL });

// Each platform's `fetch` fails with an error of its own, so the failure is named here, where it
// cannot be confused with an answer that arrived and could not be read.
api.use({ onError: ({ error }) => new UnreachableError(error) });
