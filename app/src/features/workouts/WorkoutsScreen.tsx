import { useInfiniteQuery, useQuery } from '@tanstack/react-query';

import { programQuery, settingsQuery, workoutsQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { PagedList } from '@/components/PagedList';
import { Body, Heading, Screen, SectionHeading, TextLink } from '@/components/ui';
import { say } from '@/features/privacy/say';
import { t } from '@/i18n/t';
import { isAnswered } from '@/lib/isAnswered';
import { useOnce } from '@/lib/useOnce';

import { describeState, nameWorkout } from './describeWorkout';
import { PausedNote } from './PausedNote';
import { Simulate } from './Simulate';

type Schemas = components['schemas'];

export function WorkoutsScreen() {
  const program = useQuery(programQuery());
  const settings = useQuery(settingsQuery());
  const list = useInfiniteQuery(workoutsQuery());
  // The form stands above the list, so neither is drawn before it is known whether there is one.
  const isReady = useOnce([program, settings, list].every(isAnswered));
  return (
    <Screen>
      <Heading>{t('workouts.heading')}</Heading>
      {/* Above the form, or the form would come to stand where it was. */}
      <TextLink href="/">{t('workouts.homeLink')}</TextLink>
      <Body>{say('workouts.kept')}</Body>
      {isReady ? (
        <>
          <PausedNote isPaused={settings.data?.paused ?? false} />
          <Demo program={program.data} />
          <PagedList
            list={list}
            row={Row}
            loading={t('workouts.loading')}
            empty={t('workouts.none')}
            more={t('workouts.more')}
          />
        </>
      ) : (
        <Body>{t('workouts.loading')}</Body>
      )}
    </Screen>
  );
}

/** For a program that is a demo. One that becomes a demo later, or again, puts no form there. */
function Demo({ program }: { program: Schemas['Program'] | null | undefined }) {
  const isGone = useOnce(!program?.demo);
  if (isGone || !program) return null;
  return (
    <>
      <SectionHeading>{t('simulate.heading')}</SectionHeading>
      <Simulate tracks={program.tracks} />
      <SectionHeading>{t('workouts.list')}</SectionHeading>
    </>
  );
}

function Row({ item }: { item: Schemas['Workout'] }) {
  return (
    <TextLink href={{ pathname: '/workouts/[id]', params: { id: item.id } }}>
      {t('workouts.link', { name: nameWorkout(item), state: describeState(item) })}
    </TextLink>
  );
}
