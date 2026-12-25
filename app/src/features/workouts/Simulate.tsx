import { useRouter } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import type { components } from '@/api/schema';
import { Body, BulletList } from '@/components/ui';
import { useHevyWrite } from '@/features/changes/useHevyWrite';
import { Choice } from '@/features/preview/fields';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

import { JudgingAction } from './JudgingAction';
import { JudgingFailure } from './JudgingFailure';
import { simulating } from './workoutActions';

type Schemas = components['schemas'];

const RESULTS: Schemas['SimulatedResult'][] = ['as_planned', 'missed_reps', 'partial'];

/** A workout nobody trained, so that a demo program can be watched at work. */
export function Simulate({ tracks }: { tracks: Schemas['Program']['tracks'] }) {
  const router = useRouter();
  const [track, setTrack] = useState(tracks[0]?.track ?? '');
  const [result, setResult] = useState<Schemas['SimulatedResult']>('as_planned');
  const { write, isPending, error } = useHevyWrite(simulating({ track, result }));
  return (
    <>
      <BulletList items={[t('simulate.does'), t('simulate.real')]} />
      <Choice
        label={t('simulate.lift')}
        options={tracks.map(({ track: value, name }) => ({ value, label: name }))}
        value={track}
        onChange={setTrack}
        locked={isPending}
      />
      <Choice
        label={t('simulate.result')}
        options={RESULTS.map((value) => ({ value, label: slugName('simulatedResult', value) }))}
        value={result}
        onChange={setResult}
        locked={isPending}
      />
      <JudgingAction
        name="simulate"
        busy={isPending}
        onAct={(check) =>
          write(check, (id) => router.push({ pathname: '/workouts/[id]', params: { id } }))
        }
      />
      <View role="status">{isPending && <Body>{t('simulate.pending')}</Body>}</View>
      {/* Sending it again would make another one, so it is never said to be safe. */}
      {error && <JudgingFailure error={error} lost={t('simulate.lost')} wasRead />}
    </>
  );
}
