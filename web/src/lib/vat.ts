// What the API gives for the VAT page (api/kwart/vat.py), and how an estimate is worded. All figures are calculated there.
import { formatAmount } from '#lib/format.ts';
import { t } from '#lib/i18n/index.ts';

export const SECTIONS = ['charged', 'reverse', 'deductible'] as const;
export type Section = (typeof SECTIONS)[number];
/** + is in the user's favour, − is to pay. The balance is the estimate. */
export type VatSum = Record<Section | 'balance', number>;

export interface VatRow {
	entry: number;
	date: string;
	name: string;
	treatment: string;
	category: string;
	net: number;
	rate: number;
	effect: number;
	/** Only under Deductible: the VAT, and which part of it is deducted. */
	vat?: number;
	deductible?: number;
}

export interface VatPage {
	/** All entries, whatever the quarter. */
	count: number;
	quarter: string;
	current: boolean;
	previous: string | null;
	next: string | null;
	empty: boolean;
	latest: string | null;
	vat: VatSum;
	sections: Record<Section, { rows: VatRow[]; entries: number; without: number }>;
	hints: { entry: number; hint: 'no_vat' | 'nothing_deducted' | 'charged_abroad'; date: string; name: string; category: string; default: number; treatment: string }[];
}

/** `+ € 14,45` in your favour, `− € 1.529,85` to pay, `€ 0,00` nothing to pay. */
export const signedVat = (cents: number) => formatAmount(cents, { sign: 'always' });
export const vatSide = (balance: number) => (balance > 0 ? 'favour' : balance < 0 ? 'pay' : 'zero');
export const vatWords = (balance: number) => t(`vat.${vatSide(balance)}`);

/** The address of the VAT page. */
export function vatAddress(quarter: string | null, open: readonly string[] = [], row = ''): string {
	const params = new URLSearchParams();
	if (quarter) params.set('quarter', quarter);
	if (open.length) params.set('open', open.join('.'));
	return `/vat${params.size ? `?${params}` : ''}${row && `#${row}`}`;
}

/** The sections that are open, as they stand in the address. */
export const openSections = (text: string | null) => SECTIONS.filter((one) => text?.split('.').includes(one));
