// What the API gives for the overview (api/kwart/overview.py). All figures are calculated there.
import type { Direction } from '#lib/documents.ts';
import type { Payment } from '#lib/entries.ts';
import type { VatSum } from '#lib/vat.ts';

export interface Figures {
	in: number;
	out: number;
	vat_charged: number;
	vat_reverse: number;
	vat_due: number;
	vat_deductible: number;
	/** Negative for a credit: what is taken off to know what is kept. */
	vat_estimate: number;
	/** The same, with the signs it is shown with. */
	vat: VatSum;
	kept: number;
	/** The first day of each month. */
	months: { month: string; in: number; out: number }[];
	/** Expenses, the largest first. */
	categories: { key: string; total: number }[];
	to_receive: number;
	to_pay: number;
}

type OtherYear = { year: number; quarter: string } | null;

/** Quarters are keys like `2026-Q4`. */
export interface Overview {
	/** All entries, whatever the quarter. */
	count: number;
	quarter: string;
	/** It is the quarter of today. */
	current: boolean;
	today: string;
	quarters: { key: string; started: boolean; /** It has started, and isn't an empty one from before the start date. */ open: boolean }[];
	years: { previous: OtherYear; next: OtherYear };
	days: number;
	days_passed: number;
	empty: boolean;
	/** The latest quarter with entries. */
	latest: string | null;
	figures: Figures;
	open: { entries: { id: number; name: string; direction: Direction; total: number; payment: Payment }[]; more: number };
	vat_return: { quarter: string; balance: number; due: string } | null;
	documents: number;
}
