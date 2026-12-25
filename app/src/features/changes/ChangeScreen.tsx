import { useQuery } from '@tanstack/react-query';
import { useLocalSearchParams } from 'expo-router';

import { changeQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { FocusedHeading } from '@/components/FocusedHeading';
import { OneRecord } from '@/components/OneRecord';
import { Body, Screen, TextLink } from '@/components/ui';
import { EffectView } from '@/features/proposals/EffectView';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

import { ChangeLink } from './ChangeLink';
import { ChangeWrites } from './ChangeWrites';
import { Undo } from './Undo';
import { UndoneNote } from './UndoneNote';

type Schemas = components['schemas'];

export function ChangeScreen() {
  const id = String(useLocalSearchParams().id);
  return (
    <Screen>
      <OneRecord
        record={useQuery(changeQuery(id))}
        loading={t('change.loading')}
        notFound={t('change.notFound')}
        notFoundHint={t('change.notFoundHint')}
      >
        {(change) => <ChangeView key={change.id} change={change} />}
      </OneRecord>
      <TextLink href="/changes">{t('change.listLink')}</TextLink>
      <TextLink href="/">{t('change.homeLink')}</TextLink>
    </Screen>
  );
}

function ChangeView({ change }: { change: Schemas['Change'] }) {
  const { id, kind, applied_by, created_at, workout_id, undoes, undone_by, effect } = change;
  return (
    <>
      <FocusedHeading>{slugName('proposalKind', kind)}</FocusedHeading>
      <Body>
        {t(undoes === null ? 'change.appliedBy' : 'change.undoneByActor', {
          actor: slugName('actor', applied_by),
          when: formatMoment(created_at, LOCALE),
        })}
      </Body>
      {undoes !== null && <ChangeLink id={undoes} label="change.undoes" />}
      <UndoneNote undoneBy={undone_by} />
      {change.can_undo && <Undo change={change} />}
      <ChangeWrites id={id} />
      {undoes !== null && effect.routines.length > 0 && <Body>{t('undo.plans')}</Body>}
      <EffectView effect={effect} judged={workout_id !== null} />
    </>
  );
}
