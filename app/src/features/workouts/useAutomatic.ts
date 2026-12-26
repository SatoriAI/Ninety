import { useQuery } from '@tanstack/react-query';

import { settingsQuery } from '@/api/queries';

export type Automatic = 'on' | 'off' | 'unknown';

/** Whether automatic mode is on. When that cannot be read, it is treated like on. */
export function useAutomatic(): Automatic {
  const { data, isRefetchError, isPaused } = useQuery(settingsQuery());
  if (!data || isRefetchError || isPaused) return 'unknown';
  return data.automatic ? 'on' : 'off';
}
