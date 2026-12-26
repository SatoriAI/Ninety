import { t, type MessageKey } from '@/i18n/t';

/** What the consent screen can explain. `ninety:write` is named in the contract and never granted. */
const SCOPES: Record<string, MessageKey> = {
  'ninety:read': 'assistantScope.read',
  'ninety:propose': 'assistantScope.propose',
};

/** What a scope allows. One that this build does not know is printed as it came. */
export function describeScope(scope: string): string {
  const key = Object.hasOwn(SCOPES, scope) ? SCOPES[scope] : undefined;
  return key ? t(key) : scope;
}

/** Nobody can agree to what the screen cannot explain. */
export function canBeApproved(scopes: readonly string[]): boolean {
  return scopes.every((scope) => Object.hasOwn(SCOPES, scope));
}
