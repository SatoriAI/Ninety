import { expect, test } from 'vitest';

import { t } from '@/i18n/t';

import { ApiError, SupersededError, UnreachableError, errText, waitingProposal } from './errors';
import { isRefusal } from './lostAnswer';

test('a refusal is shown in the words of the API', () => {
  const refusal = { detail: 'The proposal is out of date.', codes: ['stale'], fields: {} };
  expect(errText(new ApiError(409, refusal), t)).toBe(refusal.detail);
});

test.each([
  '<html>Bad gateway</html>',
  { detail: [{ msg: 'Field required' }], codes: [], fields: {} },
  { detail: 'upstream refused', codes: 'stale', fields: {} },
  { detail: 'upstream refused', codes: [] },
])('a body in another shape is never shown: %j', (body) => {
  expect(errText(new ApiError(502, body), t)).toBe(t('error.unexpected'));
});

test('a request that got no answer says that the server cannot be reached', () => {
  const error = new UnreachableError(new TypeError('Failed to fetch'));
  expect(errText(error, t)).toBe(t('error.unreachable'));
});

test('an answer that is not JSON is not reported as a lost connection', () => {
  expect(errText(new SyntaxError('Unexpected token <'), t)).toBe(t('error.unexpected'));
});

test('the proposal that holds a lift is known only when the API names it', () => {
  const refusal = { detail: 'One waits.', codes: ['proposal_pending'], fields: {} };
  expect(waitingProposal(new ApiError(409, { ...refusal, proposal_id: '7' }))).toBe('7');
  expect(waitingProposal(new ApiError(409, refusal))).toBeNull();
  expect(waitingProposal(new UnreachableError(null))).toBeNull();
});

test('a request that was never sent is not a lost answer, and says that nothing was sent', () => {
  expect(isRefusal(new SupersededError())).toBe(true);
  expect(isRefusal(new UnreachableError(null))).toBe(false);
  expect(errText(new SupersededError(), t)).toBe(t('error.superseded'));
});
