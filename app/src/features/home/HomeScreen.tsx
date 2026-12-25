import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams, useNavigation } from 'expo-router';
import { useEffect, useState } from 'react';

import { errText } from '@/api/errors';
import { sessionQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import {
  Body,
  Callout,
  ErrorNote,
  Heading,
  Screen,
  SectionHeading,
  TextLink,
} from '@/components/ui';
import { ContinueWithHevy } from '@/features/sign-in/ContinueWithHevy';
import { errorMessages, readSignInError } from '@/features/sign-in/parseReturn';
import { NewestWorkout } from '@/features/workouts/NewestWorkout';
import { LOCALE, t } from '@/i18n/t';
import { formatDate } from '@/lib/formatDate';
import { gate } from '@/lib/gate';

import { PendingProposals, ProgramState } from './ProgramState';
import { SignOut } from './SignOut';

type HomeNavigation = { setParams(params: { sign_in_error: undefined }): void };

export function HomeScreen() {
  // This screen's own: the router refuses to change an address that is still being opened.
  const navigation = useNavigation<HomeNavigation>();
  const { sign_in_error } = useLocalSearchParams();
  const [failure] = useState(() => readSignInError(sign_in_error));
  // It is said once. In the address, a reload or a bookmark would say it again.
  useEffect(() => {
    if (sign_in_error !== undefined) navigation.setParams({ sign_in_error: undefined });
  }, [navigation, sign_in_error]);
  return (
    <Screen>
      <Heading>{t('home.heading')}</Heading>
      {failure && (
        <ErrorNote>{t('home.nothingChanged', { reason: t(errorMessages[failure]) })}</ErrorNote>
      )}
      <SessionState />
      <ProgramState />
      <SectionHeading>{t('home.pending')}</SectionHeading>
      <PendingProposals />
      <SectionHeading>{t('home.newestWorkout')}</SectionHeading>
      <NewestWorkout />
      <TextLink href="/workouts">{t('home.workoutsLink')}</TextLink>
      <TextLink href="/proposals">{t('home.proposalsLink')}</TextLink>
      <TextLink href="/changes">{t('home.changesLink')}</TextLink>
      <TextLink href="/settings">{t('home.settingsLink')}</TextLink>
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
