import type { components } from '@/api/schema';
import { formatWeight } from '@/i18n/formatWeight';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

type Schemas = components['schemas'];

/** Whether a routine that Hevy already holds would be written over. */
export function replacesRoutines({ routines }: Schemas['Effect']): boolean {
  return routines.some(({ before }) => before !== null);
}

/** What accepting writes into Hevy, one line for the new routines and one for the replaced. */
export function describeWrites({ routines }: Schemas['Effect']): string[] {
  const created = routines.filter(({ before }) => before === null);
  const replaced = routines.filter(({ before }) => before !== null);
  const line = (key: 'accept.creates' | 'accept.replaces', written: typeof routines) =>
    written.length === 0
      ? []
      : [
          t(key, {
            count: String(written.length),
            names: written.map(({ name }) => name).join(', '),
          }),
        ];
  if (routines.length === 0) return [t('effect.noRoutines')];
  return [...line('accept.creates', created), ...line('accept.replaces', replaced)];
}

/**
 * Whether this makes the account's first change, which nothing can undo. The API has no field for
 * it. It lists the lifts that change, and only a first program lists some that had no place before;
 * a later one with the same numbers lists none at all.
 */
export function isFirstChange({ kind, effect }: Pick<Schemas['Proposal'], 'kind' | 'effect'>) {
  const { tracks } = effect;
  return kind === 'program' && tracks.length > 0 && tracks.every(({ before }) => before === null);
}

/** What became of a lift, with the line of the API where it gives one. */
export function describeVerdict({ track, outcome, held, explanation }: Schemas['Verdict']): string {
  const lift = slugName('track', track);
  if (outcome === 'skipped') return t('verdict.skipped', { lift });
  if (outcome !== null) return t('verdict.moved', { lift, outcome: slugName('outcome', outcome) });
  const reason = explanation ?? slugName('held', held ?? '');
  return t('verdict.held', { lift, reason });
}

/** What a proposal would do. One that is not about the whole program names its lifts. */
export function nameProposal({
  kind,
  effect,
}: Pick<Schemas['Proposal'] | Schemas['Change'], 'kind' | 'effect'>): string {
  const name = slugName('proposalKind', kind);
  const lifts = effect.tracks.map(({ after }) => after.name).join(', ');
  if (kind === 'program' || kind === 'preferences' || lifts === '') return name;
  return t('proposals.kindOfLifts', { kind: name, lifts });
}

/** The judged weeks a lift has left in its cycle, one line for each week and each quoted set. */
export function describeResults(results: Schemas['WeekResult'][]): string[] {
  return results.flatMap(({ week, outcome, amrap, missed }) => [
    t('result.week', { week: String(week), outcome: slugName('outcome', outcome) }),
    ...(amrap ? [t('result.amrap', quoted(amrap))] : []),
    ...(missed ? [t('result.missed', quoted(missed))] : []),
  ]);
}

function quoted({ position, weight, reps, prescribed_reps }: Schemas['QuotedSet']) {
  return {
    position: String(position),
    weight: formatWeight(weight),
    reps: String(reps),
    planned: String(prescribed_reps),
  };
}

export function describePreferences(preferences: Schemas['Preferences']): string[] {
  const { bar, plates, tm_ratio, supplemental, warmup, rounding } = preferences;
  return [
    t('preferences.bar', { bar: formatWeight(bar) }),
    t('preferences.plates', {
      plates: plates.map(({ weight }) => formatWeight(weight)).join(', '),
    }),
    t('preferences.ratio', { ratio: String(tm_ratio) }),
    t('preferences.supplemental', { supplemental: slugName('supplemental', supplemental) }),
    t(warmup ? 'preferences.warmup' : 'preferences.noWarmup'),
    t('preferences.rounding', { rounding: slugName('rounding', rounding) }),
  ];
}
