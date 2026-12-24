import { useInfiniteQuery } from '@tanstack/react-query';
import { useLocalSearchParams, useRouter } from 'expo-router';

import { errText } from '@/api/errors';
import { proposalsQuery } from '@/api/queries';
import { Body, Button, ErrorNote, Heading, Screen, TextLink } from '@/components/ui';
import { Choice } from '@/features/preview/fields';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import { ProposalLink } from './ProposalLink';
import { readStatus, STATUSES } from './readStatus';

const ALL = 'all';

export function ProposalsScreen() {
  const router = useRouter();
  const status = readStatus(useLocalSearchParams().status);
  return (
    <Screen>
      <Heading>{t('proposals.heading')}</Heading>
      <Choice
        label={t('proposals.filter')}
        options={[
          { value: ALL, label: t('proposals.all') },
          ...STATUSES.map((value) => ({ value, label: slugName('proposalStatus', value) })),
        ]}
        value={status ?? ALL}
        onChange={(chosen) => router.setParams({ status: chosen === ALL ? undefined : chosen })}
      />
      <Proposals status={status} />
      <TextLink href="/">{t('proposals.homeLink')}</TextLink>
    </Screen>
  );
}

function Proposals({ status }: { status: ReturnType<typeof readStatus> }) {
  const proposals = useInfiniteQuery(proposalsQuery(status));
  const view = gate(proposals, (items) => items.length === 0);
  switch (view.state) {
    case 'loading':
      return <Body>{t('proposals.loading')}</Body>;
    case 'error':
      return (
        <>
          <ErrorNote>{errText(view.error, t)}</ErrorNote>
          <Button onPress={() => void proposals.refetch()}>{t('proposals.tryAgain')}</Button>
        </>
      );
    case 'empty':
      return <Body>{t(status ? 'proposals.noneOfStatus' : 'proposals.none')}</Body>;
    case 'content':
      return (
        <>
          {view.data.map((proposal) => (
            <ProposalLink key={proposal.id} proposal={proposal} />
          ))}
          {proposals.hasNextPage && (
            <Button
              disabled={proposals.isFetchingNextPage}
              onPress={() => void proposals.fetchNextPage()}
            >
              {t('proposals.more')}
            </Button>
          )}
          {proposals.isFetchNextPageError && <ErrorNote>{errText(proposals.error, t)}</ErrorNote>}
        </>
      );
  }
}
