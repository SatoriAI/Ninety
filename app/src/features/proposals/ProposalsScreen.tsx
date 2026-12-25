import { useInfiniteQuery } from '@tanstack/react-query';
import { useLocalSearchParams, useRouter } from 'expo-router';

import { proposalsQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { PagedList } from '@/components/PagedList';
import { Heading, Screen, TextLink } from '@/components/ui';
import { Choice } from '@/features/preview/fields';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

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
      <PagedList
        list={useInfiniteQuery(proposalsQuery(status))}
        row={Row}
        loading={t('proposals.loading')}
        empty={t(status ? 'proposals.noneOfStatus' : 'proposals.none')}
        more={t('proposals.more')}
      />
      <TextLink href="/">{t('proposals.homeLink')}</TextLink>
    </Screen>
  );
}

function Row({ item }: { item: components['schemas']['Proposal'] }) {
  return <ProposalLink proposal={item} />;
}
