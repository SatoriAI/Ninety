type Answer<T> = { data: T | undefined; error: unknown; isPending: boolean };

type Waiting = { state: 'loading' } | { state: 'error'; error: unknown };
type Content<T> = { state: 'content'; data: T };
type Empty = { state: 'empty' };

/**
 * What a screen shows for a query. An error counts only while there is no data, so a failed
 * background refetch keeps what is on the screen. A query that can be empty says how to tell.
 */
export function gate<T>(query: Answer<T>): Waiting | Content<T>;
export function gate<T>(
  query: Answer<T>,
  isEmpty: (data: T) => boolean,
): Waiting | Empty | Content<T>;
export function gate<T>(
  query: Answer<T>,
  isEmpty?: (data: T) => boolean,
): Waiting | Empty | Content<T> {
  if (query.isPending) return { state: 'loading' };
  if (query.data === undefined) return { state: 'error', error: query.error };
  if (isEmpty?.(query.data)) return { state: 'empty' };
  return { state: 'content', data: query.data };
}
