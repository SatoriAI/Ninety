import { useQuery } from '@tanstack/react-query';

import { settingsQuery } from '@/api/queries';

/** Whether automatic mode is on; null while nobody can say, which is treated like on. */
export function useAutomatic(): boolean | null {
  const { data, isRefetchError, isPaused } = useQuery(settingsQuery());
  return data && !isRefetchError && !isPaused ? data.automatic : null;
}
