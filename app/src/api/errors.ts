import type { Translate } from '@/i18n/t';

import type { components } from './schema';

type ErrorCode = components['schemas']['ErrorCode'];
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

/** The request got no answer at all. */
export class UnreachableError extends Error {
  constructor(cause: unknown) {
    super('The API did not answer', { cause });
    this.name = 'UnreachableError';
  }
}

/** This request was not sent, because somebody else signed in or out in this tab. The page is loaded anew. */
export class SupersededError extends Error {
  constructor() {
    super('The tab holds another session than this page');
    this.name = 'SupersededError';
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

/** The API itself says that there is no such thing. A page of the host in front does not count. */
export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404 && error.body !== null;
}

export function hasCode(error: unknown, code: ErrorCode): boolean {
  return error instanceof ApiError && (error.body?.codes.includes(code) ?? false);
}

/** The proposal that has to be decided before the lifts are free, when that is why it was refused. */
export function waitingProposal(error: unknown): string | null {
  return error instanceof ApiError ? (error.body?.proposal_id ?? null) : null;
}

export function errText(error: unknown, t: Translate): string {
  if (error instanceof UnreachableError) return t('error.unreachable');
  if (error instanceof SupersededError) return t('error.superseded');
  const detail = error instanceof ApiError ? error.body?.detail : undefined;
  return detail ?? t('error.unexpected');
}
