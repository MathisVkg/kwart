// What the review screen and the waiting list share.
import { t, locale, type Key } from '#lib/i18n/index.ts';
import { formatAmount, formatLongDate, formatPercent } from '#lib/format.ts';

export const FIELDS = [
	'direction', 'party_name', 'vat_number', 'country', 'doc_type', 'invoice_number', 'invoice_date', 'due_date', 'vat_lines', 'total', 'currency'
] as const;
export type FieldName = (typeof FIELDS)[number];
/** What the user can be asked: a value that was read, or what probably follows from it. */
export type Question = FieldName | 'paid_date' | 'vat_treatment';
/** Not a value of the document itself, so it has no words to show. */
export const isRead = (one: Question): one is FieldName => one !== 'paid_date' && one !== 'vat_treatment';
/** An entry can do without these, once the user says so. */
export const OPTIONAL: readonly Question[] = ['invoice_number', 'vat_number', 'due_date', 'country'];
/** Page, then left, top, width and height in thousandths of that page. */
export type Place = [number, number, number, number, number];
export const TYPES = ['invoice', 'credit_note', 'receipt'] as const;
export const TREATMENTS = ['belgium', 'reverse_charge_eu', 'outside_eu', 'exempt'] as const;
export const RATES = [0, 600, 1200, 2100];
export const MAX_BYTES = 20 * 1024 * 1024;
export type Direction = 'in' | 'out';
/** An entry or a waiting document that is the same file, or has the same supplier and number. */
export type Known = { kind: 'entry' | 'draft'; id: number; reason: 'file' | 'number'; date: string | null; total: number | null };
/** Net in cents, rate in basis points, VAT in cents. */
export type ReadLine = [number, number, number];

export interface Waiting {
	id: number;
	name: string;
	state: 'waiting' | 'reading' | 'recognising' | 'ready' | 'failed';
	problem: string | null;
	source: 'xml' | 'pdf' | 'photo';
	supplier: string | null;
	total: number | null;
	credit: boolean;
	currency: string | null;
	questions: number;
	same_file: Known | null;
	available: boolean;
}

export type Read = { value: any; raw: string; status: 'ok' | 'flagged' | 'missing' | 'calculated'; reasons: string[] };
/** The other company: another one when the document was sent than when it was received. */
export const PARTY = ['party_name', 'vat_number', 'country'] as const;

/** What depends on the answer to "Did you send this invoice, or receive it?". */
export interface Side {
	fields: Record<(typeof PARTY)[number], Read>;
	places: Partial<Record<FieldName, Place | null>>;
	questions: Question[];
	suggestions: { category: string | null; vat_treatment: string; deductible: number | null };
	duplicate: Known | null;
}

export interface Review {
	id: number;
	name: string;
	state: 'ready' | 'failed';
	problem: string | null;
	source: Waiting['source'];
	available: boolean;
	pages: number;
	summary: { supplier: string; customer: string; items: { name: string; net: number | null }[] } | null;
	places: Partial<Record<FieldName, Place>>;
	fields: Record<FieldName, Read>;
	sides: Record<Direction, Side>;
	/** The direction isn't read from the document: this contact has always been on that side. */
	known: { direction: Direction; name: string } | null;
	/** Proposed when the document says it was paid by card or in cash. */
	paid_date: string | null;
	wrong_currency: string | null;
	categories: { key: string; deductible: number }[];
}

export interface Quality {
	type: Waiting['source'];
	documents: number;
	/** Directions that came from a known contact, and how many of them were changed. */
	known: { count: number; changed: number } | null;
	changed: number;
	silent: number;
	silent_fields: { field: FieldName; count: number }[];
	most_changed: { field: FieldName; count: number; share: number }[];
}

export const problemText = (key: string) => t(`problems.${key}` as Key);
export const fieldName = (name: string) => t(`fields.${name}` as Key);

/** Who sends most invoices to a Belgian company. A country read in a document is added to it. */
const COUNTRIES =
	'BE NL FR DE LU IE AT BG CY CZ DK EE ES FI GR HR HU IT LT LV MT PL PT RO SE SI SK GB CH NO US CA AU CN HK IL IN JP KR NZ SG TR UA'.split(' ');
export function countries(read?: string | null) {
	const names = new Intl.DisplayNames(locale, { type: 'region' });
	const codes = read && !COUNTRIES.includes(read) ? [...COUNTRIES, read] : COUNTRIES;
	return codes.map((code) => ({ value: code, label: names.of(code) ?? code })).sort((a, b) => a.label.localeCompare(b.label, locale));
}

/** The question for a value, in the words of the user. */
export function question(name: Question, value: any, direction: Direction): string {
	if (name === 'currency' || name === 'vat_treatment') return t(`questions.${name}`);
	if (value === null || value === '' || (Array.isArray(value) && !value.length)) return t('questions.empty');
	switch (name) {
		case 'direction':
			return t('questions.direction');
		case 'doc_type':
			return t(`questions.${name}_${value}` as Key);
		case 'party_name':
			return t(direction === 'in' ? 'questions.party_name_in' : 'questions.party_name', { value });
		case 'country':
			return t('questions.country', { value: new Intl.DisplayNames(locale, { type: 'region' }).of(value) ?? value });
		case 'invoice_date':
		case 'due_date':
		case 'paid_date':
			return t(`questions.${name}`, { value: formatLongDate(value, locale) });
		case 'total':
			return t('questions.total', { value: formatAmount(value) });
		case 'vat_lines': {
			const lines = value as ReadLine[];
			if (lines.every(([, , vat]) => !vat)) return t('questions.vat_lines_none');
			const parts = lines.map(([net, rate, vat]) =>
				t('questions.vat_lines_part', { net: formatAmount(net), rate: formatPercent(rate), vat: formatAmount(vat) }));
			return t('questions.vat_lines', { value: parts.join(', ') });
		}
		default:
			return t(`questions.${name}`, { value });
	}
}
