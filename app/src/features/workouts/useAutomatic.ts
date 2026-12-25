import { useQuery } from '@tanstack/react-query';

import { settingsQuery } from '@/api/queries';

/** Whether automatic mode is on. `unknown` when that cannot be read, which is treated like on. */
export function useAutomatic(): 'loading' | 'on' | 'off' | 'unknown' {
  const { data, isPending, isRefetchError, isPaused } = useQuery(settingsQuery());
  if (isPending && !isPaused) return 'loading';
  if (!data || isRefetchError || isPaused) return 'unknown';
  return data.automatic ? 'on' : 'off';
}
