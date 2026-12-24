import type { components } from '@/api/schema';
import { t } from '@/i18n/t';

export function weekName({ week, judged }: components['schemas']['WeekOffer']): string {
  return t(judged ? 'preview.week' : 'preview.deloadWeek', { week: String(week) });
}
