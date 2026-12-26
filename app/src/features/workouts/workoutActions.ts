import type { QueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { keys, readSettings, readWorkout } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import type { HevyWrite } from '@/features/changes/useHevyWrite';

type Schemas = components['schemas'];

/** Automatic mode was turned on since the screen said that it is off. Nothing was sent. */
export class ModeChangedError extends Error {
  constructor() {
    super('Automatic mode was turned on in the meantime');
    this.name = 'ModeChangedError';
  }
}

/** For an action that was described as one that cannot write into Hevy by itself. */
export async function isStillAsked(client: QueryClient): Promise<true> {
  const settings = await readSettings();
  await client.cancelQueries({ queryKey: keys.settings });
  client.setQueryData(keys.settings, settings);
  if (settings.automatic) throw new ModeChangedError();
  return true;
}

/** Judges a workout again, which Ninety reads from Hevy for it. */
export function recalculating(id: string): HevyWrite {
  return {
    key: keys.recalculating(id),
    apartFrom: keys.judging(id),
    send: async (client) => {
      const body = { workout_id: id };
      const { workouts } = await unwrap(api.POST('/api/v1/recalculations', { body }));
      for (const workout of workouts) client.setQueryData(keys.workout(workout.id), workout);
      // Hevy can refuse it, and then nothing was judged.
      return workouts.some(({ status }) => status !== 'failed') ? id : undefined;
    },
    readAgain: (client) => readWorkoutInto(client, id),
  };
}

/** Judges every workout that Hevy has and Ninety has not judged, as far back as the API looks. */
export function lookingForNew(): HevyWrite<Schemas['Workout'][]> {
  return {
    key: keys.lookingForNew,
    send: async (client) => {
      const body = { workout_id: null };
      const { workouts } = await unwrap(api.POST('/api/v1/recalculations', { body }));
      for (const workout of workouts) client.setQueryData(keys.workout(workout.id), workout);
      return workouts;
    },
  };
}

/** Prepares a proposal that counts a workout by hand. */
export function counting(id: string, body: Schemas['CountRequest']): HevyWrite {
  return {
    key: keys.counting(id),
    apartFrom: keys.judging(id),
    send: async (client) => {
      const params = { path: { workout_id: id } };
      const count = api.POST('/api/v1/workouts/{workout_id}/count', { params, body });
      const proposal = await unwrap(count);
      client.setQueryData(keys.proposal(proposal.id), proposal);
      return proposal.id;
    },
    readAgain: (client) => readWorkoutInto(client, id),
  };
}

/** Records a workout nobody trained, in a demo program. */
export function simulating(body: Schemas['SimulationRequest']): HevyWrite {
  return {
    key: keys.simulating,
    send: async (client) => {
      const workout = await unwrap(api.POST('/api/v1/demo/workouts', { body }));
      client.setQueryData(keys.workout(workout.id), workout);
      return workout.id;
    },
  };
}

async function readWorkoutInto(client: QueryClient, id: string) {
  client.setQueryData(keys.workout(id), await readWorkout(id));
}
