import { en } from './en';

type MessageKey = keyof typeof en;
export type Translate = (key: MessageKey) => string;

export const t: Translate = (key) => en[key];
