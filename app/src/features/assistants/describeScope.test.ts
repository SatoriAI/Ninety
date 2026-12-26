import { expect, test } from 'vitest';

import { t } from '@/i18n/t';

import { canBeApproved, describeScope } from './describeScope';

test('the scopes an assistant is granted are said in sentences and can be approved', () => {
  expect(describeScope('ninety:read')).toBe(t('assistantScope.read'));
  expect(describeScope('ninety:propose')).toBe(t('assistantScope.propose'));
  expect(canBeApproved(['ninety:read', 'ninety:propose'])).toBe(true);
});

test.each(['ninety:write', 'ninety:everything', 'toString', ''])(
  'the scope "%s" is printed as it came and cannot be approved',
  (scope) => {
    expect(describeScope(scope)).toBe(scope);
    expect(canBeApproved(['ninety:read', scope])).toBe(false);
  },
);
