/** The day and the minute of an instant where the reader is. */
export function formatMoment(instant: string, locale: string): string {
  const style = { dateStyle: 'long', timeStyle: 'short' } as const;
  return new Intl.DateTimeFormat(locale, style).format(new Date(instant));
}

/** The day an instant falls on where the reader is, such as "23 January 2027". */
export function formatDate(instant: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, { dateStyle: 'long' }).format(new Date(instant));
}
