import { ApiError } from '@/api/errors';

/** What is wrong, by the field of the form it is shown beside. */
export type Problems = Record<string, string[]>;

export const FIELD = { unit: 'unit', week: 'week', form: 'form' } as const;
export const liftField = (track: string) => `lift.${track}`;
export const repsField = (track: string) => `reps.${track}`;

/** The refusal without the fields that were changed since. What is about the whole form goes too. */
export function withoutProblemsOf(problems: Problems, changed: string[]): Problems {
  const gone = new Set([...changed, FIELD.form]);
  return Object.fromEntries(Object.entries(problems).filter(([field]) => !gone.has(field)));
}

/** The sentences of a refusal. A field this form does not have goes to the form as a whole. */
export function problemsOf(error: unknown, tracks: string[]): Problems {
  const fields = error instanceof ApiError ? error.body?.fields : undefined;
  const problems: Problems = {};
  for (const [path, sentences] of Object.entries(fields ?? {})) {
    (problems[fieldOf(path, tracks)] ??= []).push(...sentences);
  }
  return problems;
}

function fieldOf(path: string, tracks: string[]): string {
  const [part, track = '', ...rest] = path.split('.');
  if (part === 'week') return FIELD.week;
  // The unit is what chooses the preferences that are sent.
  if (part === 'preferences') return FIELD.unit;
  if (part !== 'training_maxes' || !tracks.includes(track)) return FIELD.form;
  return rest.at(-1) === 'reps' ? repsField(track) : liftField(track);
}
