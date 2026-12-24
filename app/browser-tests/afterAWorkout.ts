import type { components } from '@/api/schema';

type Schemas = components['schemas'];

/** A workout's proposal, which nothing can make yet: a real answer, with weights no number holds. */
export function afterAWorkout(real: Schemas['Proposal']): Schemas['Proposal'] {
  let made = 0;
  const strange = (unit: 'kg' | 'lb' = 'kg') =>
    ({ amount: `${(made += 1)}2345678901234567890.${made}0`, unit }) as const;
  const explained = () => ({
    weight: strange(),
    explanation: `as the API says: ${(made += 1)}.50`,
  });
  const quoted = (position: number) => ({
    position,
    weight: strange(),
    reps: 3,
    prescribed_reps: 5,
  });
  const position = (from: Schemas['TrackPosition'], week: number) => ({
    ...from,
    week,
    training_max: explained(),
    results: [
      { week: 1, outcome: 'complete_missed', amrap: quoted(3), missed: quoted(2) } as const,
    ],
  });
  const routine = (from: Schemas['RoutinePlan']) => ({
    ...from,
    exercises: from.exercises.map((exercise) => ({
      ...exercise,
      training_max: explained(),
      sets: exercise.sets.map((set) => ({ ...set, load: explained() })),
      note: [`  ${strange().amount}  kg`, '', 'last line '],
    })),
  });
  const [track] = real.effect.tracks;
  const [planned, created] = real.effect.routines;
  if (!track || !planned || !created) throw new Error('The API proposed no routines.');
  return {
    ...real,
    kind: 'workout',
    origin: 'workout',
    workout_id: '1',
    effect: {
      verdicts: [
        { track: 'overhead_press', outcome: 'complete_missed', held: null, explanation: null },
        { track: 'squat', outcome: null, held: 'partial', explanation: '2 of 3  main sets logged' },
      ],
      tracks: [
        { track: track.track, before: position(track.after, 1), after: position(track.after, 2) },
      ],
      preferences: null,
      routines: [
        { ...planned, before: routine(planned.after), after: routine(planned.after) },
        { ...created, before: null, after: routine(created.after) },
      ],
    },
  };
}
