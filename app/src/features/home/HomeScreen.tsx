import { useLocalSearchParams, useNavigation } from 'expo-router';
import { useEffect, useState } from 'react';

import { ErrorNote, Heading, Screen, SectionHeading, TextLink } from '@/components/ui';
import { errorMessages, readSignInError } from '@/features/sign-in/parseReturn';
import { NewestWorkout } from '@/features/workouts/NewestWorkout';
import { t } from '@/i18n/t';

import { HevyAccess } from './HevyAccess';
import { PendingProposals, ProgramState } from './ProgramState';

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
      {/* What acts has a screen of its own: everything here moves when something is read. */}
      <HevyAccess>
        <TextLink href="/access">{t('home.reconnectLink')}</TextLink>
      </HevyAccess>
      <ProgramState />
      <SectionHeading>{t('home.pending')}</SectionHeading>
      <PendingProposals />
      <SectionHeading>{t('home.newestWorkout')}</SectionHeading>
      <NewestWorkout />
      <TextLink href="/workouts">{t('home.workoutsLink')}</TextLink>
      <TextLink href="/proposals">{t('home.proposalsLink')}</TextLink>
      <TextLink href="/changes">{t('home.changesLink')}</TextLink>
      <TextLink href="/settings">{t('home.settingsLink')}</TextLink>
      <TextLink href="/access">{t('home.accessLink')}</TextLink>
      <TextLink href="/preview">{t('home.previewLink')}</TextLink>
      <TextLink href="/privacy">{t('home.privacyLink')}</TextLink>
    </Screen>
  );
}
