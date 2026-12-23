import createClient from 'openapi-fetch';

import type { paths } from './schema';

// Expo inlines this exact expression into the bundle, so it cannot be read any other way.
export const api = createClient<paths>({ baseUrl: process.env.EXPO_PUBLIC_API_URL });
