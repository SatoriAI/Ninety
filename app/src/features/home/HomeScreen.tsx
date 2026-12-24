import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';

import { errText } from '@/api/errors';
import { sessionQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { Body, Callout, ErrorNote, Heading, Screen, TextLink } from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { errorMessages, readSignInError } from '@/features/sign-in/parseReturn';
import { LOCALE, t } from '@/i18n/t';
import { formatDate } from '@/lib/formatDate';
import { gate } from '@/lib/gate';

import { SignOut } from './SignOut';

export function HomeScreen() {
  const failure = readSignInError(useLocalSearchParams().sign_in_error);
  return (
    <Screen>
      <Heading>{t('home.heading')}</Heading>
      {failure && (
        <ErrorNote>{t('home.nothingChanged', { reason: t(errorMessages[failure]) })}</ErrorNote>
      )}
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
