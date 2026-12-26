import { ApiError, hasCode, SupersededError } from './errors';

/** It was sent, and nobody heard what became of it. */
export class LostAnswerError extends Error {
  /** Whether the record was read again since, so that the screen shows how it stands. */
  readonly readAgain: boolean;
  /** When the answer was given up. */
  readonly at = Date.now();

  constructor(cause: unknown, readAgain: boolean) {
    super('Nobody knows what became of a write', { cause });
    this.name = 'LostAnswerError';
    this.readAgain = readAgain;
  }
}

/**
 * An answer the API gave on purpose, or a request that was never sent. After any other failure the
 * write can be going on.
 */
export function isRefusal(error: unknown): boolean {
  if (error instanceof SupersededError || hasCode(error, 'hevy_unavailable')) return true;
  return error instanceof ApiError && error.body !== null && error.status < 500;
}
