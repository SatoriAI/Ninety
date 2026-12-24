import { useMutation, useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { keys } from '@/api/queries';
import { unwrap } from '@/api/unwrap';

export function useRejectProposal(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => {
      const params = { path: { proposal_id: id } };
      return unwrap(api.POST('/api/v1/proposals/{proposal_id}/reject', { params }));
    },
    // The answer can also be a proposal that went out of date in the meantime.
    onSuccess: (proposal) => client.setQueryData(keys.proposal(id), proposal),
    // A refusal can mean that it was decided elsewhere, so the screen is read again too.
    onError: () => void client.invalidateQueries({ queryKey: keys.proposal(id) }),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: keys.proposalLists });
      void client.invalidateQueries({ queryKey: keys.program });
    },
  });
}
