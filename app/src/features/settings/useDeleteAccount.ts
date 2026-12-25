import { api } from '@/api/client';
import { ApiError } from '@/api/errors';
import { isRefusal, LostAnswerError } from '@/api/lostAnswer';
import { keys } from '@/api/queries';
import { endDeletedAccount } from '@/api/session';
import { ensureOk, unwrap } from '@/api/unwrap';
import { useLastingMutation } from '@/api/useLastingMutation';
import { forgetDraft } from '@/features/preview/keptDraft';

/** `again` says that it was sent before and that nobody knows what became of it. */
type Asked = { again: boolean };

/** Deletes the account. When it is gone, so are the session and the numbers typed in this tab. */
export function useDeleteAccount() {
  const { send, isPending, error } = useLastingMutation({
    mutationKey: keys.deletingAccount,
    mutationFn: async ({ again }: Asked) => {
      if (!(await isGone(again))) return;
      forgetDraft();
      endDeletedAccount();
    },
  });
  return {
    deleteAccount: () => send({ again: error instanceof LostAnswerError }),
    isPending,
    error,
  };
}

/** Fails when the account is still there, or when nobody can tell. */
async function isGone(again: boolean): Promise<boolean> {
  try {
    await ensureOk(api.DELETE('/api/v1/account'));
    return true;
  } catch (error) {
    // The first time it only says that the session is over, and the client has ended it here.
    if (isUnauthorized(error)) return again;
    if (isRefusal(error)) throw error;
    return isGoneAfter(error);
  }
}

/** Without an answer the session is asked: with its account it is gone too. */
async function isGoneAfter(lost: unknown): Promise<boolean> {
  try {
    await unwrap(api.GET('/api/v1/session'));
  } catch (error) {
    if (isUnauthorized(error)) return true;
    throw new LostAnswerError(lost, false);
  }
  throw new LostAnswerError(lost, true);
}

function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}
