// Belgian formats. Separate from the language: English text, Belgian numbers.

const NBSP = '\u00a0';
export const MINUS = '\u2212';

export interface AmountOptions {
	/** `auto` shows only a minus. `always` also shows a plus, where the direction matters. */
	sign?: 'auto' | 'always';
	/** With the € symbol. */
	symbol?: boolean;
}

/** 123456 cents: `€ 1.234,56`. Spaces are non-breaking, so an amount never wraps. */
export function formatAmount(cents: number, { sign = 'auto', symbol = true }: AmountOptions = {}): string {
	if (!Number.isSafeInteger(cents)) throw new RangeError('An amount is a whole number of cents');
	const digits = String(Math.abs(cents)).padStart(3, '0');
	const whole = digits.slice(0, -2).replace(/\B(?=(\d{3})+$)/g, '.');
	const mark = cents < 0 ? MINUS : sign === 'always' && cents > 0 ? '+' : '';
	return [mark, symbol ? '€' : '', `${whole},${digits.slice(-2)}`].filter(Boolean).join(NBSP);
}

/** 2124775 cents: `€ 21.248`. To the nearest euro, for figures that show their cents elsewhere. */
export function formatWhole(cents: number, options: AmountOptions = {}): string {
	const euros = Math.round(Math.abs(cents) / 100);
	return formatAmount((cents < 0 && euros ? -euros : euros) * 100, options).slice(0, -3);
}

/** Dates travel as `2026-12-31` and are never turned into a moment, so no time zone can shift them. */
function parts(iso: string): [string, string, string] {
	const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
	const real = match && !Number.isNaN(Date.parse(iso)) && new Date(iso).toISOString().startsWith(iso);
	if (!real) throw new RangeError('A date is written as year-month-day');
	return [match[1], match[2], match[3]];
}

/** `31/12/2026` */
export function formatDate(iso: string): string {
	const [year, month, day] = parts(iso);
	return `${day}/${month}/${year}`;
}

/** `Q4 2026` */
export function formatQuarter(iso: string): string {
	const [year, month] = parts(iso);
	return `Q${Math.ceil(Number(month) / 3)}${NBSP}${year}`;
}

/** `14 January 2027` */
export function formatLongDate(iso: string, locale: string): string {
	parts(iso);
	return new Intl.DateTimeFormat(locale, { dateStyle: 'long', timeZone: 'UTC' }).format(new Date(iso));
}

/** `25 January` */
export function formatDayMonth(iso: string, locale: string): string {
	parts(iso);
	return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long', timeZone: 'UTC' }).format(new Date(iso));
}

/** `18 Dec` or `18 Dec 2026` */
export function formatDay(iso: string, locale: string, year = false): string {
	parts(iso);
	return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: year ? 'numeric' : undefined, timeZone: 'UTC' }).format(new Date(iso));
}

/** `Dec` */
export function formatShortMonth(iso: string, locale: string): string {
	parts(iso);
	return new Intl.DateTimeFormat(locale, { month: 'short', timeZone: 'UTC' }).format(new Date(iso));
}

/** `December 2026` */
export function formatMonth(iso: string, locale: string): string {
	parts(iso);
	return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(iso));
}

/** A moment, as `22/12/2026, 03:15` in Belgium, wherever the server or the browser is. */
export function formatMoment(iso: string): string {
	const text = new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Brussels' }).format(new Date(iso));
	const [day, time] = text.split(' ');
	return `${formatDate(day)},${NBSP}${time}`;
}

/** `12 KB` or `3,4 MB` */
export function formatSize(bytes: number): string {
	const kilobytes = Math.max(1, Math.round(bytes / 1000));
	return kilobytes < 1000 ? `${kilobytes}${NBSP}KB` : `${formatAmount(Math.round(bytes / 10_000), { symbol: false }).slice(0, -1)}${NBSP}MB`;
}

/** Lower case, without accents or double spaces: to compare what is typed with a name. */
export const fold = (text: string) => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ').trim();

/** The totals that a search text can mean: `1.234,56` exactly, `1234` with any cents. */
export function searchedTotal(text: string): [number, number] | null {
	const cents = parseAmount(text.replace('+', ''));
	if (cents === null) return null;
	const exact = /[.,]\d{1,2}$/.test(text.trim());
	return [Math.abs(cents), Math.abs(cents) + (exact ? 0 : 99)];
}

/** 2100 basis points: `21%` */
export function formatPercent(bp: number): string {
	return `${formatHundredths(bp).replace(/,?0+$/, '')}%`;
}

const formatHundredths = (value: number) => formatAmount(value, { symbol: false });

/** What someone types: `1.234,56`, `1234.56`, `€ 12`. Null when it isn't an amount. */
export function parseAmount(text: string): number | null {
	const typed = text.replace(/[\s€]/g, '').replace(MINUS, '-');
	const match =
		/^(-?)(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?$/.exec(typed) ??
		/^(-?)(\d{1,3}(?:,\d{3})+|\d+)\.(\d{1,2})$/.exec(typed);
	if (!match) return null;
	const cents = Number(match[2].replace(/[.,]/g, '') + (match[3] ?? '').padEnd(2, '0'));
	if (!Number.isSafeInteger(cents)) return null;
	return match[1] && cents ? -cents : cents;
}

/** `50` or `8,5`, in basis points. Null when it isn't between 0 and 100. */
export function parsePercent(text: string): number | null {
	const bp = parseAmount(text.replace('%', ''));
	return bp !== null && bp >= 0 && bp <= 10000 ? bp : null;
}

/** `31/12/2026`, `1.2.26` or `2026-12-31`, as `2026-12-31`. Null when the day doesn't exist. */
export function parseDate(text: string): string | null {
	const typed = text.trim();
	const match = /^(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4}|\d{2})$/.exec(typed);
	const iso = match ? `${match[3].padStart(4, '20')}-${match[2].padStart(2, '0')}-${match[1].padStart(2, '0')}` : typed;
	try {
		parts(iso);
		return iso;
	} catch {
		return null;
	}
}
