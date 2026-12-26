import type { components } from '@/api/schema';
import { Body, BulletList, SectionHeading } from '@/components/ui';
import { Card, Cards, RoutineCard, TrainingMax } from '@/features/preview/RoutineCards';
import { t } from '@/i18n/t';

import { describePreferences, describeResults, describeVerdict } from './describeEffect';

type Schemas = components['schemas'];

type EffectViewProps = {
  effect: Schemas['Effect'];
  /** Whether a workout is behind it. A skip has a verdict too, and no workout. */
  judged: boolean;
  /** Whether it is only what would happen, and nothing was done. */
  imagined?: boolean;
};

/** What a change does, as the API gives it: nothing here is worked out by the app. */
export function EffectView({ effect, judged, imagined = false }: EffectViewProps) {
  const { verdicts, tracks, preferences, routines } = effect;
  return (
    <>
      {verdicts.length > 0 && (
        <>
          {judged && (
            <SectionHeading>{t(imagined ? 'effect.wouldDo' : 'effect.verdicts')}</SectionHeading>
          )}
          <BulletList items={verdicts.map(describeVerdict)} />
        </>
      )}
      {preferences && (
        <Cards>
          <Card name={t('effect.settingsBefore')}>
            <BulletList items={describePreferences(preferences.before)} />
          </Card>
          <Card name={t('effect.settingsAfter')}>
            <BulletList items={describePreferences(preferences.after)} />
          </Card>
        </Cards>
      )}
      {tracks.length > 0 && <SectionHeading>{t('effect.lifts')}</SectionHeading>}
      {tracks.map(({ track, before, after }) => (
        <Cards key={track}>
          {before && (
            <Position position={before} name={t('effect.before', { name: before.name })} />
          )}
          <Position
            position={after}
            name={t(before ? 'effect.after' : 'effect.newLift', { name: after.name })}
          />
        </Cards>
      ))}
      {routines.length > 0 ? (
        <>
          <SectionHeading>{t('effect.routines')}</SectionHeading>
          <Body>{t('preview.planned')}</Body>
        </>
      ) : (
        <Body>{t('effect.noRoutines')}</Body>
      )}
      {routines.map(({ session, name, before, after, replaces }) => (
        <Cards key={session}>
          {before && <RoutineCard routine={before} name={t('effect.routineBefore', { name })} />}
          <RoutineCard
            routine={after}
            name={t(replaces ? 'effect.routineAfter' : 'effect.newRoutine', { name })}
          />
        </Cards>
      ))}
    </>
  );
}

function Position({ position, name }: { position: Schemas['TrackPosition']; name: string }) {
  const { cycle, week, training_max, results } = position;
  return (
    <Card name={name}>
      <Body>{t('position', { cycle: String(cycle), week: String(week) })}</Body>
      <TrainingMax trainingMax={training_max} />
      {results.length > 0 && <BulletList items={describeResults(results)} />}
    </Card>
  );
}
