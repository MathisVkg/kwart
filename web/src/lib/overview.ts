// What the API gives for the overview (api/kwart/overview.py). All figures are calculated there.
import type { Direction } from '#lib/documents.ts';
import type { Payment } from '#lib/entries.ts';
import { formatLongDate } from '#lib/format.ts';
import { locale, t } from '#lib/i18n/index.ts';

export interface Figures {
	in: number;
	out: number;
	vat_charged: number;
	vat_reverse: number;
	vat_due: number;
	vat_deductible: number;
	/** Negative for a credit. */
	vat_estimate: number;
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
	quarters: { key: string; started: boolean }[];
	years: { previous: OtherYear; next: OtherYear };
	days: number;
	days_passed: number;
	due: string;
	/** Negative once the date has passed. */
	days_left: number;
	empty: boolean;
	/** The latest quarter with entries. */
	latest: string | null;
	figures: Figures;
	open: { entries: { id: number; name: string; direction: Direction; total: number; payment: Payment }[]; more: number };
	vat_return: { quarter: string; estimate: number; days_left: number } | null;
	documents: number;
}

/** `due in 34 days`, `due tomorrow`, `due today`, `was due on 25 October 2026` */
export function dueText(daysLeft: number, date: string): string {
	if (daysLeft < 0) return t('overview.wasDue', { date: formatLongDate(date, locale) });
	return daysLeft === 0 ? t('overview.dueToday') : daysLeft === 1 ? t('overview.dueTomorrow') : t('overview.dueIn', { count: daysLeft });
}
