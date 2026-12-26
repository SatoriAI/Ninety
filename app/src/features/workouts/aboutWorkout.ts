import type { components } from '@/api/schema';

/** What each action on a workout is given. */
export type AboutWorkout = {
  workout: components['schemas']['Workout'];
  /** Whether anything about the workout is being asked. */
  busy: boolean;
};
