import { useInfiniteQuery } from '@tanstack/react-query';
import { View } from 'react-native';

import { assistantsQuery } from '@/api/queries';
import { PagedList } from '@/components/PagedList';
import { Body, Callout, Heading, Screen, TextLink } from '@/components/ui';
import { t } from '@/i18n/t';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { ConnectedAssistant } from './ConnectedAssistant';
import { useEndAccess } from './useEndAccess';

/** A page of its own, because a list that grows and shrinks would move the switches around it. */
export function AssistantsScreen() {
  const list = useInfiniteQuery(assistantsQuery());
  const { last } = useEndAccess();
  const ended = last?.status === 'success' ? last.variables : undefined;
  // The row is gone, and the focus with it.
  const line = useShowWhenNew(ended?.id ?? null);
  return (
    <Screen>
      <Heading>{t('assistants.heading')}</Heading>
      <Body>{t('assistants.late')}</Body>
      <Body>{t('assistants.ending')}</Body>
      <View ref={line} tabIndex={-1}>
        {ended && <Callout>{t('assistants.ended', { host: ended.client_host })}</Callout>}
      </View>
      <PagedList
        list={list}
        row={ConnectedAssistant}
        loading={t('assistants.loading')}
        empty={t('assistants.none')}
        more={t('assistants.more')}
      />
      <TextLink href="/settings">{t('assistants.settingsLink')}</TextLink>
    </Screen>
  );
}
