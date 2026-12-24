import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { View } from 'react-native';

import { ApiError, errText } from '@/api/errors';
import { proposalQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { Body, Button, Callout, ErrorNote, Heading, Screen, TextLink } from '@/components/ui';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';
import { gate } from '@/lib/gate';

import { replacesRoutines } from './describeEffect';
import { EffectView } from './EffectView';
import { Reject } from './Reject';

export function ProposalScreen() {
  return (
    <Screen>
      <ProposalState id={String(useLocalSearchParams().id)} />
      <TextLink href="/proposals">{t('proposal.listLink')}</TextLink>
      <TextLink href="/">{t('proposal.homeLink')}</TextLink>
    </Screen>
  );
}

function ProposalState({ id }: { id: string }) {
  const proposal = useQuery(proposalQuery(id));
  const view = gate(proposal);
  switch (view.state) {
    case 'loading':
      return <Body>{t('proposal.loading')}</Body>;
    case 'error':
      if (view.error instanceof ApiError && view.error.status === 404)
        return (
          <>
            <Heading>{t('proposal.notFound')}</Heading>
            <Body>{t('proposal.notFoundHint')}</Body>
          </>
        );
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button onPress={() => void proposal.refetch()}>{t('proposal.tryAgain')}</Button>
        </>
      );
    case 'content':
      return <ProposalView proposal={view.data} />;
  }
}

function ProposalView({ proposal }: { proposal: components['schemas']['Proposal'] }) {
  const { id, kind, origin, created_at, decided_at, status, workout_id, effect } = proposal;
  return (
    <>
      <Heading>{slugName('proposalKind', kind)}</Heading>
      <Body>
        {t('proposal.origin', {
          origin: slugName('proposalOrigin', origin),
          when: formatMoment(created_at, LOCALE),
        })}
      </Body>
      <View role="status">
        <Callout>{slugName('proposalState', status)}</Callout>
      </View>
      {decided_at && (
        <Body>{t('proposal.decided', { when: formatMoment(decided_at, LOCALE) })}</Body>
      )}
      <EffectView effect={effect} judged={workout_id !== null} />
      {status === 'pending' && (
        <>
          {replacesRoutines(effect) && <Callout>{t('proposal.replaces')}</Callout>}
          <Body>{t('proposal.acceptingComesNext')}</Body>
          <Reject id={id} />
        </>
      )}
    </>
  );
}
