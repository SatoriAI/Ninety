import { useInfiniteQuery } from '@tanstack/react-query';

import { errText } from '@/api/errors';
import { workoutsQuery } from '@/api/queries';
import { Body, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import { describeState, nameWorkout } from './describeWorkout';

/** What became of the workout that was recorded last, in one line. */
export function NewestWorkout() {
  const view = gate(useInfiniteQuery(workoutsQuery()));
  if (view.state === 'loading') return <Body>{t('workouts.loading')}</Body>;
  if (view.state === 'error') return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
  const [newest] = view.data;
  if (!newest) return <Body>{t('workouts.none')}</Body>;
  return (
    <Body>{t('workouts.link', { name: nameWorkout(newest), state: describeState(newest) })}</Body>
  );
}
