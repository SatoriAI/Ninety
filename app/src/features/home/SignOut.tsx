import { useState } from 'react';

import { errText } from '@/api/errors';
import { QuietButton } from '@/components/QuietButton';
import { TwoSteps } from '@/components/TwoSteps';
import { ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';

import { NotCheckedError, useSignOut, useSignOutEverywhere } from './useSignOut';

export function SignOut() {
  const here = useSignOut();
  const everywhere = useSignOutEverywhere();
  const [armed, setArmed] = useState<'everywhere' | null>(null);
  const busy = here.isPending || everywhere.isPending;
  return (
    <>
      {/* It takes one step and stands among buttons that take two, so it must not catch the second
          half of a press on one of them when the page moves. */}
      <QuietButton disabled={busy} onPress={() => here.mutate()} waitsFor="every">
        {t('home.signOut')}
      </QuietButton>
      <TwoSteps
        label={t('home.signOutEverywhere')}
        actions={[
          {
            name: 'everywhere',
            first: t('home.signOutEverywhere'),
            keep: t('home.staySignedIn'),
            confirm: t('home.signOutEverywhereConfirm'),
            question: t('home.signOutEverywhereStep'),
            onConfirm: () => everywhere.mutate(),
          },
        ]}
        armed={armed}
        onArm={setArmed}
        busy={busy}
      />
      {everywhere.error && <ErrorNote>{failureOf(everywhere.error)}</ErrorNote>}
    </>
  );
}

function failureOf(error: Error): string {
  if (error instanceof NotCheckedError)
    return t('home.signOutEverywhereUnknown', { reason: errText(error.cause, t) });
  return t('home.signOutEverywhereFailed', { reason: errText(error, t) });
}
