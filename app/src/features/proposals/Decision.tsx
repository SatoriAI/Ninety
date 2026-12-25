import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { View } from 'react-native';

import { errText } from '@/api/errors';
import type { components } from '@/api/schema';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList, Callout, ErrorNote } from '@/components/ui';
import { WriteFailure } from '@/features/changes/WriteFailure';
import { accepting, readProposalInto, useHevyWrite } from '@/features/changes/useHevyWrite';
import { t } from '@/i18n/t';

import { describeWrites, isFirstChange, replacesRoutines } from './describeEffect';
import { useRejectProposal } from './useRejectProposal';

type Schemas = components['schemas'];

/** What accepting would do, said before it can be done, and the two ways to decide. */
export function Decision({ proposal }: { proposal: Schemas['Proposal'] }) {
  const { id, effect } = proposal;
  const client = useQueryClient();
  const { write, isPending: isAccepting, error } = useHevyWrite(accepting(id));
  const reject = useRejectProposal(id);
  const [armed, setArmed] = useState<'accept' | 'reject' | null>(null);
  // What the person has read. It is calculated again when another proposal is accepted.
  const [seen, setSeen] = useState(effect);
  const isNew = !isSameEffect(seen, effect);
  // Once said, it stays until the decision: taking it away would move the buttons below it.
  const [wasNew, setWasNew] = useState(false);
  const busy = isAccepting || reject.isPending;
  const writes = effect.routines.length > 0;

  function arm(decision: 'accept' | 'reject' | null) {
    setWasNew(wasNew || isNew);
    setSeen(effect);
    setArmed(decision);
  }

  async function isAsSeen() {
    const now = await readProposalInto(client, id);
    return now.status === 'pending' && isSameEffect(now.effect, seen);
  }

  return (
    <>
      <BulletList items={describeWrites(effect)} />
      {replacesRoutines(effect) && <Body>{t('proposal.replaces')}</Body>}
      {isFirstChange(proposal) && <Body>{t('accept.first')}</Body>}
      {(isNew || wasNew) && <Callout>{t('accept.changed')}</Callout>}
      <TwoSteps
        label={t('accept.firstStep')}
        actions={[
          {
            name: 'accept',
            first: t('accept.accept'),
            keep: t('accept.notNow'),
            confirm: t(writes ? 'accept.confirm' : 'accept.confirmNoWrite'),
            question: t('accept.secondStep'),
            onConfirm: () => write(isAsSeen),
          },
          {
            name: 'reject',
            first: t('proposal.reject'),
            keep: t('proposal.keep'),
            confirm: t('proposal.rejectConfirm'),
            question: t('proposal.rejectStep'),
            onConfirm: () => reject.mutate(),
          },
        ]}
        armed={isNew ? null : armed}
        onArm={arm}
        busy={busy}
      />
      <View role="status">
        {isAccepting && <Body>{t(writes ? 'accept.writing' : 'accept.accepting')}</Body>}
      </View>
      {error && <WriteFailure error={error} lost={t('accept.lost')} />}
      {reject.error && <ErrorNote>{errText(reject.error, t)}</ErrorNote>}
    </>
  );
}

function isSameEffect(one: Schemas['Effect'], other: Schemas['Effect']): boolean {
  return JSON.stringify(one) === JSON.stringify(other);
}
