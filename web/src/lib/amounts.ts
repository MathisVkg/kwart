// The arithmetic of an entry, for the review and for entries typed by hand. Whole cents and basis points only.
import type { Direction } from '#lib/documents.ts';

/** A quotient of whole numbers, rounded half up. */
const halfUp = (part: number, whole: number) => Math.floor((2 * part + whole) / (2 * whole));

/** An amount times a rate, rounded half up, without fractions. */
export function share(cents: number, bp: number): number {
	const rounded = halfUp(Math.abs(cents) * bp, 10000);
	return cents < 0 ? -rounded : rounded;
}

/** The net part of an amount that includes VAT. */
export function withoutVat(total: number, bp: number): number {
	const rounded = halfUp(Math.abs(total) * 10000, 10000 + bp);
	return total < 0 ? -rounded : rounded;
}

export interface Amounts {
	net: number | null;
	vat: number | null;
	total: number | null;
}
export type AmountName = keyof Amounts;

/**
 * Works out what wasn't typed from what was: net or total, with the rate, gives the rest.
 * A typed value always stays. When all three are typed they can disagree, see `advice`.
 */
export function solve({ net, vat, total }: Amounts, bp: number, typed: Record<AmountName, boolean>): Amounts {
	const [hasVat, hasTotal] = [typed.vat && vat !== null, typed.total && total !== null];
	if (hasTotal && !(typed.net && net !== null)) {
		net = hasVat ? total! - vat! : withoutVat(total!, bp);
		return { net, vat: total! - net, total };
	}
	if (net === null) return { net, vat: hasVat ? vat : null, total: null };
	if (hasTotal) return { net, vat: hasVat ? vat : total! - net, total };
	const own = hasVat ? vat! : share(net, bp);
	return { net, vat: own, total: net + own };
}

/** What can't be right about typed amounts, and the value that would be. */
export type Advice = { kind: 'sum' | 'vat' | 'split'; expected: number } | null;

export function advice({ net, vat, total }: Amounts, bp: number, typed: Record<AmountName, boolean>): Advice {
	if (net === null || vat === null) return null;
	if (typed.total && total !== null && net + vat !== total) return { kind: 'sum', expected: net + vat };
	const expected = share(net, bp);
	if (Math.abs(vat - expected) <= 2) return null; // a few cents, to match the document
	return typed.vat ? { kind: 'vat', expected } : typed.net && typed.total ? { kind: 'split', expected } : null;
}

export const isForeign = (treatment: string) => treatment === 'reverse_charge_eu' || treatment === 'outside_eu';

export interface SummaryLine {
	net: number;
	rate: number;
	vat: number;
	deductible: number;
}

/** Spec 5.1. `due` is the Belgian VAT that the buyer declares when the seller charges none. */
export function summary(direction: Direction, treatment: string, lines: SummaryLine[]) {
	const sum = (values: number[]) => values.reduce((all, one) => all + one, 0);
	const net = sum(lines.map((one) => one.net));
	const vat = sum(lines.map((one) => one.vat));
	const total = net + vat;
	if (direction === 'in') return { total, net, vat, due: 0, back: 0, cost: 0 };
	const foreign = isForeign(treatment);
	const own = lines.map((one) => (foreign ? share(one.net, one.rate) : treatment === 'belgium' ? one.vat : 0));
	const back = sum(own.map((cents, i) => share(cents, lines[i].deductible)));
	const due = foreign ? sum(own) : 0;
	return { total, net, vat, due, back, cost: total + due - back };
}

/** What a summary shows, by the names of the texts in `manual`. VAT with the signs of the estimate: + is in the user's favour. */
export function summaryRows(direction: Direction, treatment: string, { net, vat, due, back, cost }: ReturnType<typeof summary>) {
	if (direction === 'in') return [['charged', -vat], ['yours', net]] as const;
	if (isForeign(treatment)) return [['owed', -due], ['back', back], ['cost', cost]] as const;
	return treatment === 'exempt' ? ([['cost', cost]] as const) : ([['back', back], ['cost', cost]] as const);
}
