import { useState } from 'react';

import { errText } from '@/api/errors';
import { Button, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';

import { useSignOut, useSignOutEverywhere } from './useSignOut';

export function SignOut() {
  const here = useSignOut();
  const everywhere = useSignOutEverywhere();
  const [armed, setArmed] = useState(false);
  const busy = here.isPending || everywhere.isPending;
  return (
    <>
      <Button disabled={busy} onPress={() => here.mutate()}>
        {t('home.signOut')}
      </Button>
      <Button disabled={busy} onPress={() => (armed ? everywhere.mutate() : setArmed(true))}>
        {t(armed ? 'home.signOutEverywhereConfirm' : 'home.signOutEverywhere')}
      </Button>
      {armed && (
        <Button disabled={busy} onPress={() => setArmed(false)}>
          {t('home.staySignedIn')}
        </Button>
      )}
      {everywhere.error && (
        <ErrorNote>
          {t('home.signOutEverywhereFailed', { reason: errText(everywhere.error, t) })}
        </ErrorNote>
      )}
    </>
  );
}
