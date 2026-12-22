// The period of the list, as it stands in the address: `2026-12`, `2026-Q4`, `2026` or `all`. The invoice date decides.

export const UNITS = ['month', 'quarter', 'year', 'all'] as const;
export type Unit = (typeof UNITS)[number];

export interface Period {
	key: string;
	unit: Unit;
	/** First and last day, both included. */
	start: string | null;
	end: string | null;
}

const LENGTH = { month: 1, quarter: 3, year: 12 };
const two = (number: number) => String(number).padStart(2, '0');

/** `month` counts from January of the year 0. */
function make(unit: Exclude<Unit, 'all'>, month: number): Period | null {
	const length = LENGTH[unit];
	const first = Math.floor(month / length) * length;
	const [year, from] = [Math.floor(first / 12), first % 12];
	if (year < 2000 || year > 2099) return null;
	const until = from + length;
	const days = new Date(Date.UTC(year, until, 0)).getUTCDate();
	const key = unit === 'year' ? `${year}` : unit === 'quarter' ? `${year}-Q${from / 3 + 1}` : `${year}-${two(from + 1)}`;
	return { key, unit, start: `${year}-${two(from + 1)}-01`, end: `${year}-${two(until)}-${days}` };
}

const ALL: Period = { key: 'all', unit: 'all', start: null, end: null };
const monthOf = (iso: string) => Number(iso.slice(0, 4)) * 12 + Number(iso.slice(5, 7)) - 1;

/** The month, quarter or year that a date is in. */
export const periodOf = (iso: string, unit: Unit): Period => (unit === 'all' ? ALL : (make(unit, monthOf(iso)) ?? ALL));

/** Anything else than a period gives the current quarter. */
export function parsePeriod(key: string | null, today: string): Period {
	const match = /^(\d{4})(?:-(?:Q([1-4])|(0[1-9]|1[0-2])))?$/.exec(key ?? '');
	const found = match && make(match[2] ? 'quarter' : match[3] ? 'month' : 'year', Number(match[1]) * 12 + (match[2] ? (Number(match[2]) - 1) * 3 : match[3] ? Number(match[3]) - 1 : 0));
	return key === 'all' ? ALL : (found ?? periodOf(today, 'quarter'));
}

/** The one before (-1) or after (1). Null where there is none. */
export function beside(period: Period, by: 1 | -1): Period | null {
	return period.unit === 'all' ? null : make(period.unit, monthOf(period.start!) + by * LENGTH[period.unit]);
}

/** Another length around the same time: today when it's in there, otherwise the end of the period. */
export function resize(period: Period, unit: Unit, today: string): Period {
	const inside = period.unit === 'all' || (today >= period.start! && today <= period.end!);
	return periodOf(inside ? today : period.end!, unit);
}
