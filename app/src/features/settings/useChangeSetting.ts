import { useQueryClient, type QueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { isRefusal, LostAnswerError } from '@/api/lostAnswer';
import { keys, readSettings } from '@/api/queries';
import type { components } from '@/api/schema';
import { unwrap } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';

type Settings = components['schemas']['Settings'];

export type Switch = keyof Settings;

type Change = { name: Switch; on: boolean };

/**
 * Turns one switch. The API replaces all of them, so they are read right before, and the others are
 * sent as they are now and not as this screen last showed them.
 */
export function useChangeSetting() {
  const client = useQueryClient();
  return useLastingMutation({
    mutationKey: keys.changingSettings,
    mutationFn: async ({ name, on }: Change) => {
      const now = await readInto(client);
      if (now[name] === on) return;
      try {
        const body = { ...now, [name]: on };
        await show(client, await unwrap(api.PUT('/api/v1/settings', { body })));
      } catch (error) {
        const wasRead = await readInto(client).then(
          () => true,
          () => false,
        );
        throw isRefusal(error) ? error : new LostAnswerError(error, wasRead);
      }
    },
  });
}

async function readInto(client: QueryClient): Promise<Settings> {
  const settings = await readSettings();
  await show(client, settings);
  return settings;
}

/** A read that is on its way was asked before, and would put an older answer over this one. */
async function show(client: QueryClient, settings: Settings): Promise<void> {
  await client.cancelQueries({ queryKey: keys.settings });
  client.setQueryData(keys.settings, settings);
}
