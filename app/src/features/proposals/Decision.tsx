import { useState } from 'react';
import { View } from 'react-native';

import { errText } from '@/api/errors';
import type { components } from '@/api/schema';
import { TwoSteps } from '@/components/TwoSteps';
import { Body, BulletList, Callout, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';

import { AcceptFailure } from './AcceptFailure';
import { describeWrites, isFirstChange, replacesRoutines } from './describeEffect';
import { isSameEffect, useAccept } from './useAccept';
import { useRejectProposal } from './useRejectProposal';

/** What accepting would do, said before it can be done, and the two ways to decide. */
export function Decision({ proposal }: { proposal: components['schemas']['Proposal'] }) {
  const { id, effect } = proposal;
  const { accept, isPending: accepting, error } = useAccept(id);
  const reject = useRejectProposal(id);
  const [armed, setArmed] = useState<'accept' | 'reject' | null>(null);
  // What the person has read. It is calculated again when another proposal is accepted.
  const [seen, setSeen] = useState(effect);
  const isNew = !isSameEffect(seen, effect);
  // Once said, it stays until the decision: taking it away would move the buttons below it.
  const [wasNew, setWasNew] = useState(false);
  const busy = accepting || reject.isPending;
  const writes = effect.routines.length > 0;

  function arm(decision: 'accept' | 'reject' | null) {
    setWasNew(wasNew || isNew);
    setSeen(effect);
    setArmed(decision);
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
            onConfirm: () => accept(seen),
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
        {accepting && <Body>{t(writes ? 'accept.writing' : 'accept.accepting')}</Body>}
      </View>
      {error && <AcceptFailure error={error} />}
      {reject.error && <ErrorNote>{errText(reject.error, t)}</ErrorNote>}
    </>
  );
}
