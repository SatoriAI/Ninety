import { useInfiniteQuery, useQuery } from '@tanstack/react-query';

import { programQuery, workoutsQuery } from '@/api/queries';
import type { components } from '@/api/schema';
import { PagedList } from '@/components/PagedList';
import { Body, Heading, Screen, SectionHeading, TextLink } from '@/components/ui';
import { say } from '@/features/privacy/say';
import { t } from '@/i18n/t';

import { describeState, nameWorkout } from './describeWorkout';
import { Simulate } from './Simulate';

export function WorkoutsScreen() {
  const program = useQuery(programQuery()).data;
  return (
    <Screen>
      <Heading>{t('workouts.heading')}</Heading>
      <Body>{say('workouts.kept')}</Body>
      {program?.demo && (
        <>
          <SectionHeading>{t('simulate.heading')}</SectionHeading>
          <Simulate tracks={program.tracks} />
          <SectionHeading>{t('workouts.list')}</SectionHeading>
        </>
      )}
      <PagedList
        list={useInfiniteQuery(workoutsQuery())}
        row={Row}
        loading={t('workouts.loading')}
        empty={t('workouts.none')}
        more={t('workouts.more')}
      />
      <TextLink href="/">{t('workouts.homeLink')}</TextLink>
    </Screen>
  );
}

function Row({ item }: { item: components['schemas']['Workout'] }) {
  return (
    <TextLink href={{ pathname: '/workouts/[id]', params: { id: item.id } }}>
      {t('workouts.link', { name: nameWorkout(item), state: describeState(item) })}
    </TextLink>
  );
}
