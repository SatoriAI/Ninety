import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { hasCode } from '@/api/errors';
import { changeQuery, keys, proposalQuery, type ProposalStatus } from '@/api/queries';
import type { components } from '@/api/schema';
import { useLastError } from '@/api/useLastingMutation';
import { FocusedHeading } from '@/components/FocusedHeading';
import { OneRecord } from '@/components/OneRecord';
import { Body, Callout, Screen, TextLink } from '@/components/ui';
import { ChangeWrites } from '@/features/changes/ChangeWrites';
import { UndoneNote } from '@/features/changes/UndoneNote';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { Decision } from './Decision';
import { EffectView } from './EffectView';

export function ProposalScreen() {
  const id = String(useLocalSearchParams().id);
  const record = useQuery(proposalQuery(id));
  // One that went out of date can be deleted while somebody still reads it.
  const failures = [useLastError(keys.accepting(id)), useLastError(keys.rejecting(id))];
  const isGone = failures.some((error) => hasCode(error, 'not_found'));
  return (
    <Screen>
      {isGone ? (
        <>
          <FocusedHeading>{t('proposal.gone')}</FocusedHeading>
          <Body>{t('proposal.goneHint')}</Body>
        </>
      ) : (
        <OneRecord
          record={record}
          loading={t('proposal.loading')}
          notFound={t('proposal.notFound')}
          notFoundHint={t('proposal.notFoundHint')}
        >
          {(proposal) => <ProposalView key={proposal.id} proposal={proposal} />}
        </OneRecord>
      )}
      <TextLink href="/proposals">{t('proposal.listLink')}</TextLink>
      <TextLink href="/">{t('proposal.homeLink')}</TextLink>
    </Screen>
  );
}

function ProposalView({ proposal }: { proposal: components['schemas']['Proposal'] }) {
  const { kind, origin, created_at, decided_at, status, demo, workout_id, change_id, effect } =
    proposal;
  return (
    <>
      <FocusedHeading>{slugName('proposalKind', kind)}</FocusedHeading>
      <Body>
        {t('proposal.origin', {
          origin: slugName('proposalOrigin', origin),
          when: formatMoment(created_at, LOCALE),
        })}
      </Body>
      {demo && <Body>{t('proposal.demo')}</Body>}
      <Status status={status} />
      {decided_at && (
        <Body>{t('proposal.decided', { when: formatMoment(decided_at, LOCALE) })}</Body>
      )}
      {status === 'pending' && <Decision proposal={proposal} />}
      {change_id && <MadeChange id={change_id} />}
      <EffectView effect={effect} judged={workout_id !== null} />
    </>
  );
}

/** The change a proposal became. It can have been undone since, and then it does not stand. */
function MadeChange({ id }: { id: string }) {
  const { data } = useQuery(changeQuery(id));
  return (
    <>
      {data && <UndoneNote undoneBy={data.undone_by} />}
      <ChangeWrites id={id} />
    </>
  );
}

/** Once it is decided, the buttons are gone and the focus with them, so it comes here. */
function Status({ status }: { status: ProposalStatus }) {
  const line = useShowWhenNew(status);
  const [opened] = useState(status);
  const decided = status !== opened;
  return (
    <View ref={line} role={decided ? undefined : 'status'} tabIndex={-1}>
      <Callout>{slugName('proposalState', status)}</Callout>
    </View>
  );
}
