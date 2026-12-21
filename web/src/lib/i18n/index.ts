import en from './en.json' with { type: 'json' };
import { translate } from './translate.ts';

type Paths<T> = { [K in keyof T & string]: T[K] extends string ? K : `${K}.${Paths<T[K]>}` }[keyof T & string];
export type Key = Paths<typeof en>;

/** One file per language. Each language writes its own name. */
export const languages = { en: { name: 'English', messages: en } };
export type Language = keyof typeof languages;
export const language: Language = 'en';
/** How dates and countries are written in that language. */
export const locale = 'en-GB';

function missing(key: string) {
	if (import.meta.env?.DEV) console.warn(`No '${language}' text for '${key}'`);
}

export function t(key: Key, params?: Record<string, string | number>): string {
	return translate(languages[language].messages, en, key, params, missing);
}

/** Categories are stored as keys, so their names follow the language. */
export const categoryName = (key: string): string => t(`categories.${key}` as Key);

/** `30 seconds`, `15 minutes` */
export function duration(seconds: number): string {
	if (seconds <= 90) return t('time.seconds', { count: seconds });
	return t('time.minutes', { count: Math.ceil(seconds / 60) });
}
