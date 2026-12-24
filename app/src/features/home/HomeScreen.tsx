import { useQuery } from '@tanstack/react-query';

import { errText } from '@/api/errors';
import { sessionQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { Body, Callout, ErrorNote, Heading, Screen, TextLink } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { LOCALE, t } from '@/i18n/t';
import { formatDate } from '@/lib/formatDate';
import { gate } from '@/lib/gate';

import { SignOut } from './SignOut';

export function HomeScreen() {
  return (
    <Screen>
      <Heading>{t('home.heading')}</Heading>
      <SessionState />
      <SignOut />
      <TextLink href="/preview">{t('home.previewLink')}</TextLink>
      <TextLink href="/privacy">{t('home.privacyLink')}</TextLink>
    </Screen>
  );
}

function SessionState() {
  const view = gate(useQuery(sessionQuery()));
  switch (view.state) {
    case 'loading':
      return <Body>{t('home.loading')}</Body>;
    case 'error':
      return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
    case 'content':
      return <HevyConnection session={view.data} />;
  }
}

function HevyConnection({ session }: { session: components['schemas']['Session'] }) {
  if (session.hevy === 'connected') return <Body>{t('home.connected')}</Body>;
  return (
    <>
      <Body>{t('home.reconnect')}</Body>
      {session.deletion_at && (
        <Callout>{t('home.deletion', { date: formatDate(session.deletion_at, LOCALE) })}</Callout>
      )}
      <ContinueWithHevy />
    </>
  );
}
