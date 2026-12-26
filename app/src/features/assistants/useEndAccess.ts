import { useQueryClient, type InfiniteData } from '@tanstack/react-query';

import { api } from '@/api/client';
import { ApiError } from '@/api/errors';
import { isRefusal, LostAnswerError } from '@/api/lostAnswer';
import { assistantsQuery, keys } from '@/api/queries';
import type { components } from '@/api/schema';
import { ensureOk } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';

type Assistant = components['schemas']['Assistant'];
type Page = components['schemas']['AssistantPage'];

/** Ends the access of one assistant, one at a time. `last` says which, to the list and its rows. */
export function useEndAccess() {
  const client = useQueryClient();
  return useLastingMutation({
    mutationKey: keys.endingAccess,
    mutationFn: async ({ id }: Assistant) => {
      await end(id);
      // Waited for, so that nothing can be pressed on a row that has ended.
      await client.invalidateQueries({ queryKey: keys.assistants });
      // The list may not have been read, and then it still has the row.
      client.setQueryData(assistantsQuery().queryKey, (list) => list && without(id, list));
    },
  });
}

function without(id: string, list: InfiniteData<Page, string | null>) {
  const pages = list.pages.map((page) => ({
    ...page,
    items: page.items.filter((item) => item.id !== id),
  }));
  return { ...list, pages };
}

async function end(id: string): Promise<void> {
  const params = { path: { assistant_id: id } };
  try {
    await ensureOk(api.DELETE('/api/v1/assistants/{assistant_id}', { params }));
  } catch (error) {
    // It was ended before, or its time ran out.
    if (error instanceof ApiError && error.status === 404) return;
    throw isRefusal(error) ? error : new LostAnswerError(error, false);
  }
}
