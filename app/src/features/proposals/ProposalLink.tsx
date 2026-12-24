import type { components } from '@/api/schema';
import { TextLink } from '@/components/ui';
import { slugName } from '@/i18n/slugName';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

export function ProposalLink({ proposal }: { proposal: components['schemas']['Proposal'] }) {
  const { id, kind, status, created_at } = proposal;
  return (
    <TextLink href={{ pathname: '/proposals/[id]', params: { id } }}>
      {t('proposals.link', {
        kind: slugName('proposalKind', kind),
        status: slugName('proposalStatus', status),
        when: formatMoment(created_at, LOCALE),
      })}
    </TextLink>
  );
}
