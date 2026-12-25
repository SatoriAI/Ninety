import type { components } from '@/api/schema';
import { slugName } from '@/i18n/slugName';
import { t } from '@/i18n/t';

type Schemas = components['schemas'];

export type RoutineState = {
  session: string;
  name: string;
  /** Every sentence about it, in the order to read them. */
  sentences: string[];
  /** Whether this change still has to bring it into Hevy, so that trying again does something. */
  owed: boolean;
  /** The newer change that writes this routine now. */
  takenBy: string | null;
};

/** What became of each routine. `program` says which change writes it now, when it is known. */
export function describeRoutines(
  change: Schemas['Change'],
  program: Schemas['Program'] | null | undefined,
): RoutineState[] {
  return change.routines.map((write) => {
    const { session, hevy, failure } = write;
    const planned = change.effect.routines.find((routine) => routine.session === session);
    const owner = program?.routines.find((routine) => routine.session === session)?.change_id;
    const takenBy = hevy !== 'written' && owner && owner !== change.id ? owner : null;
    return {
      session,
      name: planned?.name ?? session,
      sentences: takenBy ? [t('failure.taken_over')] : describeWrite(write, change.undoes !== null),
      // Who took it over is not always known here, but the API says that somebody did.
      owed: hevy !== 'written' && failure !== 'taken_over' && takenBy === null,
      takenBy,
    };
  });
}

function describeWrite(
  { hevy, failure, created, differed }: Schemas['RoutineWrite'],
  isUndo: boolean,
): string[] {
  if (hevy === 'pending') return [t('write.pending')];
  if (hevy === 'failed') return [slugName('failure', failure ?? '')];
  if (hevy !== 'written') return [hevy];
  const replaced = isUndo ? 'write.putBack' : 'write.replaced';
  return [
    t(created === null ? 'write.written' : created ? 'write.created' : replaced),
    ...(differed ? [t('write.differed')] : []),
  ];
}

/** Whether Hevy did not answer for a routine that this change still owes, so it can change soon. */
export function isWaitingForHevy(
  change: Schemas['Change'] | undefined,
  program: Schemas['Program'] | null | undefined,
): boolean {
  if (!change) return false;
  const waiting = new Set(
    change.routines.filter(({ hevy }) => hevy === 'pending').map(({ session }) => session),
  );
  return describeRoutines(change, program).some(
    ({ owed, session }) => owed && waiting.has(session),
  );
}
