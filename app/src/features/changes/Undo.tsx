import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import type { components } from '@/api/schema';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList, Callout } from '@/components/ui';
import { t } from '@/i18n/t';
import { useShowWhenNew } from '@/lib/useShowWhenNew';

import { describeUndo } from './describeUndo';
import { NotTheLastError, readChangeInto, undoing, useHevyWrite } from './useHevyWrite';
import { WriteFailure } from './WriteFailure';

type UndoProps = { change: components['schemas']['Change'] };

/**
 * For the one change that `can_undo` marks. Nothing else says which that is. When another takes its
 * place while this one is being undone, it says so instead.
 */
export function Undo({ change }: UndoProps) {
  const { id, can_undo, undone_by } = change;
  const { error } = useHevyWrite(undoing(id));
  const isRefused = error instanceof NotTheLastError && !can_undo && undone_by === null;
  const refusal = useShowWhenNew(isRefused);
  if (can_undo) return <UndoControl change={change} />;
  if (!isRefused) return null;
  return (
    <View ref={refusal} tabIndex={-1}>
      <Callout>{t('undo.notTheLast')}</Callout>
    </View>
  );
}

function UndoControl({ change }: UndoProps) {
  const { id, routines } = change;
  const router = useRouter();
  const client = useQueryClient();
  const { write, isPending, error } = useHevyWrite(undoing(id));
  const [armed, setArmed] = useState<'undo' | null>(null);
  const writes = routines.length > 0;

  async function canStillUndo() {
    const now = await readChangeInto(client, id);
    if (!now.can_undo && now.undone_by === null) throw new NotTheLastError();
    return now.can_undo;
  }

  return (
    <>
      <BulletList items={describeUndo(change)} />
      <TwoSteps
        label={t('undo.undo')}
        actions={[
          {
            name: 'undo',
            first: t('undo.undo'),
            keep: t('undo.keep'),
            confirm: t(writes ? 'undo.confirm' : 'undo.confirmNoWrite'),
            question: t('undo.step'),
            onConfirm: () =>
              write(canStillUndo, (made) =>
                router.push({ pathname: '/changes/[id]', params: { id: made } }),
              ),
          },
        ]}
        armed={armed}
        onArm={setArmed}
        busy={isPending}
      />
      <View role="status">
        {isPending && <Body>{t(writes ? 'undo.writing' : 'undo.undoing')}</Body>}
      </View>
      {error && !(error instanceof NotTheLastError) && (
        <WriteFailure error={error} lost={t('undo.lost')} />
      )}
    </>
  );
}
