// What the list, the entry page and the form share.
import type { Direction, TREATMENTS, TYPES } from '#lib/documents.ts';
import { formatDate, formatDay } from '#lib/format.ts';
import { categoryName, locale, t, type Key } from '#lib/i18n/index.ts';

export const SHOWS = ['all', 'in', 'out', 'unpaid'] as const;
export type Show = (typeof SHOWS)[number];
export type Payment = { status: 'paid' | 'due' | 'expected' | 'overdue' | 'unpaid'; date: string | null };
type Treatment = (typeof TREATMENTS)[number];
type EntryType = (typeof TYPES)[number];

export interface Row {
	id: number;
	date: string;
	name: string;
	category: string;
	vat_treatment: Treatment;
	direction: Direction;
	type: EntryType;
	vat: number;
	total: number;
	payment: Payment;
}

export interface List {
	/** All entries, and the date of the latest one. */
	count: number;
	latest: string | null;
	in_period: number;
	in: number;
	out: number;
	categories: string[];
	entries: Row[];
}

export interface Entry {
	id: number;
	direction: Direction;
	type: EntryType;
	name: string;
	vat_number: string | null;
	country: string | null;
	category: string;
	invoice_number: string | null;
	invoice_date: string;
	due_date: string | null;
	paid_date: string | null;
	payment: Payment;
	vat_treatment: Treatment;
	note: string | null;
	source: 'xml' | 'pdf' | 'photo' | 'manual';
	created: string;
	changed: string | null;
	/** Other entries of the same contact. */
	others: number;
	total: number;
	lines: { net: number; rate: number; vat: number; deductible: number }[];
}

export interface DeletedEntry {
	id: number;
	name: string;
	date: string;
	direction: Direction;
	type: EntryType;
	total: number;
	deleted: string;
	days_left: number;
}

export interface Contact {
	id: number;
	name: string;
	vat_number: string | null;
	country: string | null;
	category: string | null;
	vat_treatment: Treatment | null;
	deductible: number | null;
}

export interface Choices {
	contacts: Contact[];
	categories: { key: string; deductible: number }[];
}

/** An expense lowers what is left, and a credit note does the opposite. */
export const signed = (entry: { direction: Direction; total: number }) => (entry.direction === 'in' ? entry.total : -entry.total);

/** When an entry was probably paid: on its due date once that has passed, otherwise today. */
export const proposedPayment = (payment: Payment, today: string) => (payment.status === 'overdue' && payment.date ? payment.date : today);

/** `Software, reverse charge`, and whether it is a credit note. */
export function kind(row: { category: string; vat_treatment: string; type: string }): string {
	return [
		categoryName(row.category),
		row.vat_treatment !== 'belgium' && t(`entries.treatments.${row.vat_treatment}` as Key),
		row.type === 'credit_note' && t('entries.credit')
	].filter(Boolean).join(', ');
}

/** `18 Dec`, with the year when it isn't clear from the date beside it. */
export const near = (iso: string, other: string) =>
	formatDay(iso, locale, Math.abs(Date.parse(iso) - Date.parse(other)) > 180 * 86_400_000);

export function paymentText({ status, date }: Payment, invoiceDate: string, inside = false): string {
	return t(`${inside ? 'paymentInside' : 'payment'}.${status}` as Key, { date: date ? near(date, invoiceDate) : '' });
}

export const paymentLong = ({ status, date }: Payment) => t(`payment.${status}`, { date: date ? formatDate(date) : '' });

/** `vat`, `open` and `row` bring back the VAT page when an entry was opened there. */
const KEPT = ['period', 'show', 'category', 'no_vat', 'vat', 'open', 'row'] as const;
export type Choice = Partial<Record<(typeof KEPT)[number], string | null>>;

/** What another page needs to know to bring back the same list. */
export function kept(params: URLSearchParams): Choice {
	return Object.fromEntries(KEPT.map((name) => [name, params.get(name)]));
}

/** An address with the period and the filters of the list. The search text is never part of it. */
export function address(choice: Choice, extra: Record<string, string | number> = {}, path = '/entries'): string {
	const params = new URLSearchParams();
	for (const name of KEPT) if (choice[name] && !(name === 'show' && choice[name] === 'all')) params.set(name, choice[name]!);
	for (const [name, value] of Object.entries(extra)) params.set(name, String(value));
	return params.size ? `${path}?${params}` : path;
}
