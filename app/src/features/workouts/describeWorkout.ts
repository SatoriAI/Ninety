import type { components } from '@/api/schema';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

type Workout = components['schemas']['Workout'];
type Lift = { track: string; name: string };

/** What became of a workout, in words. */
export function describeState({ status, held }: Pick<Workout, 'status' | 'held'>): string {
  if (status === 'held' && held !== null)
    return t('workout.held', { reason: slugName('held', held) });
  return slugName('workoutStatus', status);
}

/** When it was and which lifts it was judged for, as far as Ninety knows. */
export function nameWorkout({
  source,
  started_at,
  verdicts,
}: Pick<Workout, 'source' | 'started_at' | 'verdicts'>): string {
  const when = started_at === null ? t('workout.noStart') : formatMoment(started_at, LOCALE);
  const lifts = verdicts.map(({ name }) => name);
  return [slugName('workoutSource', source), ...lifts, when].join(', ');
}

/**
 * The lifts it can be counted for. One from a Ninety routine was judged for the lifts of that
 * routine, and any other can be counted for each lift of the program. The API refuses the rest.
 */
export function liftsToCount(
  { verdicts }: Pick<Workout, 'verdicts'>,
  program: { tracks: readonly Lift[] } | null | undefined,
): Lift[] {
  const lifts = verdicts.length > 0 ? verdicts : (program?.tracks ?? []);
  return lifts.map(({ track, name }) => ({ track, name }));
}
