import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { errText } from '@/api/errors';
import { sessionQuery } from '@/api/queries';
import { Body, Callout, ErrorNote } from '@/components/ui';
import { LOCALE, t } from '@/i18n/t';
import { formatDate } from '@/lib/formatDate';
import { gate } from '@/lib/gate';

/** Whether Ninety still reaches the Hevy account, and `children` to connect it again when not. */
export function HevyAccess({ children }: { children: ReactNode }) {
  const view = gate(useQuery(sessionQuery()));
  if (view.state === 'loading') return <Body>{t('home.loading')}</Body>;
  if (view.state === 'error') return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
  const { hevy, deletion_at } = view.data;
  if (hevy === 'connected') return <Body>{t('home.connected')}</Body>;
  return (
    <>
      <Body>{t('home.reconnect')}</Body>
      {deletion_at && (
        <Callout>{t('home.deletion', { date: formatDate(deletion_at, LOCALE) })}</Callout>
      )}
      {children}
    </>
  );
}
