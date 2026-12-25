import type { components } from '@/api/schema';
import { TextLink } from '@/components/ui';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

import { nameProposal } from './describeEffect';

export function ProposalLink({ proposal }: { proposal: components['schemas']['Proposal'] }) {
  const { id, status, created_at, demo } = proposal;
  return (
    <TextLink href={{ pathname: '/proposals/[id]', params: { id } }}>
      {t(demo ? 'proposals.linkDemo' : 'proposals.link', {
        name: nameProposal(proposal),
        status: slugName('proposalStatus', status),
        when: formatMoment(created_at, LOCALE),
      })}
    </TextLink>
  );
}
