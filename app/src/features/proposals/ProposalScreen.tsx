import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { View } from 'react-native';

import { changeQuery, proposalQuery, type ProposalStatus } from '@/api/queries';
import type { components } from '@/api/schema';
import { FocusedHeading } from '@/components/FocusedHeading';
import { OneRecord } from '@/components/OneRecord';
import { Body, Callout, Screen, TextLink } from '@/components/ui';
import { ChangeWrites } from '@/features/changes/ChangeWrites';
import { UndoneNote } from '@/features/changes/UndoneNote';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';
import { showAtTop } from '@/lib/showAtTop';

import { Decision } from './Decision';
import { EffectView } from './EffectView';

export function ProposalScreen() {
  const id = String(useLocalSearchParams().id);
  return (
    <Screen>
      <OneRecord
        record={useQuery(proposalQuery(id))}
        loading={t('proposal.loading')}
        notFound={t('proposal.notFound')}
        notFoundHint={t('proposal.notFoundHint')}
      >
        {(proposal) => <ProposalView key={proposal.id} proposal={proposal} />}
      </OneRecord>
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
  const line = useRef<ComponentRef<typeof View>>(null);
  const [opened] = useState(status);
  const decided = status !== opened;
  useEffect(() => {
    if (decided) showAtTop(line.current);
  }, [decided]);
  return (
    <View ref={line} role={decided ? undefined : 'status'} tabIndex={-1}>
      <Callout>{slugName('proposalState', status)}</Callout>
    </View>
  );
}
