import type { Translate } from '@/i18n/t';

import type { components } from './schema';

type ErrorBody = components['schemas']['ErrorBody'];

export class ApiError extends Error {
  readonly status: number;
  /** Null when the answer was not the API's own error body, for example a proxy's HTML page. */
  readonly body: ErrorBody | null;

  constructor(status: number, body: unknown) {
    super(`The API answered ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.body = isErrorBody(body) ? body : null;
  }
}

function isErrorBody(body: unknown): body is ErrorBody {
  return (
    typeof body === 'object' &&
    body !== null &&
    'detail' in body &&
    typeof body.detail === 'string' &&
    'codes' in body &&
    Array.isArray(body.codes) &&
    'fields' in body &&
    typeof body.fields === 'object' &&
    body.fields !== null
  );
}

export function errText(error: unknown, t: Translate): string {
  if (!(error instanceof ApiError)) return t('error.unreachable');
  return error.body?.detail ?? t('error.unexpected');
}
