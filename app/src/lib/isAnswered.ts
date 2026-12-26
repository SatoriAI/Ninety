type Query = { isPending: boolean; isPaused: boolean };

/** Whether a read has ended, well or not. Without a connection it does not, and nobody waits. */
export function isAnswered({ isPending, isPaused }: Query): boolean {
  return !isPending || isPaused;
}
