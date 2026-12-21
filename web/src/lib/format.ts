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
