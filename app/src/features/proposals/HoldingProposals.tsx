import { useInfiniteQuery } from '@tanstack/react-query';

import { errText } from '@/api/errors';
import { proposalsQuery } from '@/api/queries';
import { Body, ErrorNote } from '@/components/ui';
import { t } from '@/i18n/t';
import { gate } from '@/lib/gate';

import { ProposalLink } from './ProposalLink';

/** What has to be decided before the lifts are free. An assistant's proposal holds none. */
export function HoldingProposals() {
  const view = gate(useInfiniteQuery(proposalsQuery('pending')));
  switch (view.state) {
    case 'loading':
      return <Body>{t('proposals.loading')}</Body>;
    case 'error':
      return <ErrorNote>{errText(view.error, t)}</ErrorNote>;
    case 'content':
      return view.data
        .filter(({ origin }) => origin !== 'assistant')
        .map((proposal) => <ProposalLink key={proposal.id} proposal={proposal} />);
  }
}
