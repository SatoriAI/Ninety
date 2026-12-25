import {
  useMutation,
  useMutationState,
  useQueryClient,
  type MutationState,
} from '@tanstack/react-query';

type LastingMutation<Data, Variables> = {
  mutationKey: readonly string[];
  /** Every request that starts with this key is one at a time. Its own, unless it says more. */
  apartFrom?: readonly string[];
  mutationFn: (variables: Variables) => Promise<Data>;
  onSettled?: () => void;
};

/**
 * A request that belongs to what it is about and not to the screen: leaving drops nothing, coming
 * back finds it, and there is one at a time.
 */
export function useLastingMutation<Data, Variables>(options: LastingMutation<Data, Variables>) {
  const client = useQueryClient();
  const { mutate } = useMutation(options);
  const filters = { mutationKey: options.mutationKey };
  const last = useMutationState({
    filters,
    select: ({ state }) => state as MutationState<Data, Error, Variables>,
  }).at(-1);
  return {
    /** `onSuccess` is called only while the screen that asked is still open. */
    send: (variables: Variables, onSuccess?: (data: Data) => void) => {
      // Asked of the cache, because a second press can come before the button is drawn disabled.
      if (client.isMutating({ mutationKey: options.apartFrom ?? options.mutationKey }) > 0) return;
      mutate(variables, { onSuccess });
    },
    last,
    isPending: last?.status === 'pending',
    error: last?.error ?? null,
  };
}

/** Why the last such request failed, for a place that does not send it. */
export function useLastError(mutationKey: readonly string[]): Error | null {
  return useMutationState({ filters: { mutationKey }, select: errorOf }).at(-1) ?? null;
}

function errorOf({ state }: { state: MutationState<unknown, Error, unknown> }): Error | null {
  return state.error;
}
