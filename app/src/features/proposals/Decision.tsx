import { useState } from 'react';
import { View } from 'react-native';

import { errText } from '@/api/errors';
import type { components } from '@/api/schema';
import { Body, BulletList, Button, Callout, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';

import { AcceptFailure } from './AcceptFailure';
import { describeWrites, isFirstChange, replacesRoutines } from './describeEffect';
import { isSameEffect, useAccept } from './useAccept';
import { Step } from './Step';
import { useRejectProposal } from './useRejectProposal';

/** What accepting would do, said before it can be done, and the two ways to decide. */
export function Decision({ proposal }: { proposal: components['schemas']['Proposal'] }) {
  const { id, effect } = proposal;
  const { accept, isPending: accepting, error } = useAccept(id);
  const reject = useRejectProposal(id);
  const [armed, setArmed] = useState<'accept' | 'reject' | null>(null);
  const [pressed, setPressed] = useState(false);
  // What the person has read. It is calculated again when another proposal is accepted.
  const [seen, setSeen] = useState(effect);
  const isNew = !isSameEffect(seen, effect);
  const busy = accepting || reject.isPending;
  const writes = effect.routines.length > 0;

  function arm(decision: 'accept' | 'reject') {
    setSeen(effect);
    setArmed(decision);
    setPressed(true);
  }

  return (
    <>
      <BulletList items={describeWrites(effect)} />
      {replacesRoutines(effect) && <Body>{t('proposal.replaces')}</Body>}
      {isFirstChange(proposal) && <Body>{t('accept.first')}</Body>}
      {isNew && <Callout>{t('accept.changed')}</Callout>}
      {(armed === null || isNew) && (
        <Step label={t('accept.firstStep')} takesFocus={pressed}>
          <Button disabled={busy} onPress={() => arm('accept')}>
            {t('accept.accept')}
          </Button>
          <Button disabled={busy} onPress={() => arm('reject')}>
            {t('proposal.reject')}
          </Button>
        </Step>
      )}
      {armed === 'accept' && !isNew && (
        <Step label={t('accept.secondStep')} takesFocus={pressed}>
          <Button disabled={busy} onPress={() => accept(seen)}>
            {t(writes ? 'accept.confirm' : 'accept.confirmNoWrite')}
          </Button>
          <Button disabled={busy} onPress={() => setArmed(null)}>
            {t('accept.notNow')}
          </Button>
        </Step>
      )}
      {armed === 'reject' && !isNew && (
        <Step label={t('proposal.rejectStep')} takesFocus={pressed}>
          <Button disabled={busy} onPress={() => reject.mutate()}>
            {t('proposal.rejectConfirm')}
          </Button>
          <Button disabled={busy} onPress={() => setArmed(null)}>
            {t('proposal.keep')}
          </Button>
        </Step>
      )}
      <View role="status">
        {accepting && <Body>{t(writes ? 'accept.writing' : 'accept.accepting')}</Body>}
      </View>
      {error && <AcceptFailure error={error} />}
      {reject.error && <ErrorNote>{errText(reject.error, t)}</ErrorNote>}
    </>
  );
}
