import { useState } from 'react';

import { errText } from '@/api/errors';
import { Button, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';

import { useRejectProposal } from './useRejectProposal';

export function Reject({ id }: { id: string }) {
  const reject = useRejectProposal(id);
  const [armed, setArmed] = useState(false);
  return (
    <>
      <Button
        disabled={reject.isPending}
        onPress={() => (armed ? reject.mutate() : setArmed(true))}
      >
        {t(armed ? 'proposal.rejectConfirm' : 'proposal.reject')}
      </Button>
      {armed && (
        <Button disabled={reject.isPending} onPress={() => setArmed(false)}>
          {t('proposal.keep')}
        </Button>
      )}
      {reject.error && <ErrorNote>{errText(reject.error, t)}</ErrorNote>}
    </>
  );
}
