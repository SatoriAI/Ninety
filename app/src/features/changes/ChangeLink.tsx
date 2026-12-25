import { useQuery } from '@tanstack/react-query';

import { changeQuery } from '@/api/queries';
import { TextLink } from '@/components/ui';
import { nameProposal } from '@/features/proposals/describeEffect';
import { LOCALE, t } from '@/i18n/t';
import { formatMoment } from '@/lib/formatDate';

type ChangeLinkProps = {
  id: string;
  label: 'change.undoes' | 'change.undoneBy' | 'workout.change';
};

/** A link to another change, which is named as soon as it is read. */
export function ChangeLink({ id, label }: ChangeLinkProps) {
  const { data } = useQuery(changeQuery(id));
  const change = data
    ? t('changes.link', {
        name: nameProposal(data),
        when: formatMoment(data.created_at, LOCALE),
      })
    : t('change.unnamed');
  return (
    <TextLink href={{ pathname: '/changes/[id]', params: { id } }}>{t(label, { change })}</TextLink>
  );
}
