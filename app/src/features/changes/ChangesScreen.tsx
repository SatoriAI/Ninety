import { useInfiniteQuery } from '@tanstack/react-query';

import { changesQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { PagedList } from '@/components/PagedList';
import { Heading, Screen, TextLink } from '@/components/ui';
import { nameProposal } from '@/features/proposals/describeEffect';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

export function ChangesScreen() {
  return (
    <Screen>
      <Heading>{t('changes.heading')}</Heading>
      <PagedList
        list={useInfiniteQuery(changesQuery())}
        row={Row}
        loading={t('changes.loading')}
        empty={t('changes.none')}
        more={t('changes.more')}
      />
      <TextLink href="/">{t('changes.homeLink')}</TextLink>
    </Screen>
  );
}

function Row({ item }: { item: components['schemas']['Change'] }) {
  const { id, created_at, undone_by } = item;
  return (
    <TextLink href={{ pathname: '/changes/[id]', params: { id } }}>
      {t(undone_by === null ? 'changes.link' : 'changes.linkUndone', {
        name: nameProposal(item),
        when: formatMoment(created_at, LOCALE),
      })}
    </TextLink>
  );
}
