import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import type { components } from '@/api/schema';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList } from '@/components/ui';
import { t } from '@/i18n/t';

import { describeUndo } from './describeUndo';
import { readChangeInto, undoing, useHevyWrite } from './useHevyWrite';
import { WriteFailure } from './WriteFailure';

/** For the one change that `can_undo` marks. Nothing else says which that is. */
export function Undo({ change }: { change: components['schemas']['Change'] }) {
  const { id, routines } = change;
  const router = useRouter();
  const client = useQueryClient();
  const { write, isPending, error } = useHevyWrite(undoing(id));
  const [armed, setArmed] = useState<'undo' | null>(null);
  const writes = routines.length > 0;

  async function canStillUndo() {
    return (await readChangeInto(client, id)).can_undo;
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
      {error && <WriteFailure error={error} lost={t('undo.lost')} />}
    </>
  );
}
