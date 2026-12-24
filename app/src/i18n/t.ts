import { en } from './en';

export const LOCALE = 'en-GB';

export type MessageKey = keyof typeof en;
export type Translate = (key: MessageKey, values?: Record<string, string>) => string;

/** A `{name}` in the message is replaced by the value of that name. */
export const t: Translate = (key, values = {}) =>
  en[key].replace(/\{(\w+)\}/g, (placeholder, name: string) => values[name] ?? placeholder);
