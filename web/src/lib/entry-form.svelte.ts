// The form of an entry: its values, what follows from them, and what is still needed. For the review, a new entry and a correction.
import { advice, isForeign, solve, summary, type AmountName } from '#lib/amounts.ts';
import type { Direction, ReadLine } from '#lib/documents.ts';
import type { Contact } from '#lib/entries.ts';
import { formatAmount, formatDate, formatPercent, parseAmount, parseDate, parsePercent } from '#lib/format.ts';

export const plain = (cents: number | null) => (cents === null ? '' : formatAmount(cents, { symbol: false }).replace(/\u00a0/g, ''));
export const percent = (bp: number) => formatPercent(bp).slice(0, -1);
const date = (iso: string | null | undefined) => (iso ? formatDate(iso) : '');

export interface Line {
	key: number;
	net: string;
	rate: string;
	vat: string;
	total: string;
	deductible: string;
	/** Typed here by the user, so never replaced without asking. */
	typed: Record<AmountName | 'deductible', boolean>;
	/** The VAT comes from a document or a saved entry. */
	given: boolean;
}

export interface Start {
	direction: Direction;
	type: string;
	name?: string | null;
	vat_number?: string | null;
	country?: string | null;
	invoice_number?: string | null;
	invoice_date?: string | null;
	due_date?: string | null;
	paid_date?: string | null;
	category?: string | null;
	vat_treatment: string;
	note?: string | null;
	lines: { net: number | null; rate: number; vat: number | null; deductible?: number }[];
	/** The total of the document. Without one, the total is the sum of the lines. */
	total?: number | null;
}

/** What was used last for this contact, or what the document suggests. */
export interface Base {
	category: string | null;
	vat_treatment: string;
	deductible: number | null;
}

interface Options {
	categories: { key: string; deductible: number }[];
	base: Base;
	/** Today in Belgium: nothing can be paid later than that. */
	today: string;
	/** There is a document, so its total is typed apart and compared with the lines. */
	printed: boolean;
}

export class EntryForm {
	#key = 0;
	readonly categories: Options['categories'];
	readonly today: string;
	readonly printed: boolean;
	base = $state.raw<Base>({ category: null, vat_treatment: 'belgium', deductible: null });

	direction = $state<Direction>('out');
	type = $state('invoice');
	name = $state('');
	vatNumber = $state('');
	country = $state('');
	number = $state('');
	invoiceDate = $state('');
	dueDate = $state('');
	paidDate = $state('');
	category = $state('');
	treatment = $state('belgium');
	note = $state('');
	total = $state('');
	lines = $state<Line[]>([]);
	/** The suggested treatment follows the category, until another one is chosen by hand. */
	treatmentChosen = $state(false);

	constructor(start: Start, { categories, base, today, printed }: Options) {
		this.categories = categories;
		this.today = today;
		this.printed = printed;
		this.base = base;
		this.direction = start.direction;
		this.type = start.type;
		this.name = start.name ?? '';
		this.vatNumber = start.vat_number ?? '';
		this.country = start.country ?? '';
		this.number = start.invoice_number ?? '';
		this.invoiceDate = date(start.invoice_date);
		this.dueDate = date(start.due_date);
		this.paidDate = date(start.paid_date);
		this.category = start.category ?? '';
		this.treatment = start.vat_treatment;
		this.note = start.note ?? '';
		this.total = plain(start.total ?? null);
		this.lines = start.lines.map((one) => this.#line(one));
	}

	#line({ net, rate, vat, deductible }: Start['lines'][number]): Line {
		return {
			key: ++this.#key,
			net: plain(net),
			rate: String(rate),
			vat: plain(vat),
			total: net === null || vat === null ? '' : plain(net + vat),
			deductible: percent(deductible ?? this.defaultDeductible),
			typed: { net: false, vat: false, total: false, deductible: false },
			given: vat !== null
		};
	}

	// --- What is typed, as values. All sums are in whole cents.
	amounts = $derived(
		this.lines.map((one) => ({
			net: parseAmount(one.net),
			rate: Number(one.rate),
			vat: parseAmount(one.vat),
			deductible: this.direction === 'in' ? 0 : parsePercent(one.deductible)
		}))
	);
	net = $derived(this.amounts.every((one) => one.net !== null) ? this.amounts.reduce((sum, one) => sum + one.net!, 0) : null);
	vat = $derived(this.amounts.every((one) => one.vat !== null) ? this.amounts.reduce((sum, one) => sum + one.vat!, 0) : null);
	sum = $derived(this.net === null || this.vat === null ? null : this.net + this.vat);
	totalCents = $derived.by(() => (this.printed ? parseAmount(this.total) : this.sum));
	addsUp = $derived(this.sum !== null && this.totalCents !== null && Math.abs(this.sum - this.totalCents) <= 2);
	invoiceIso = $derived(parseDate(this.invoiceDate));
	dueIso = $derived(parseDate(this.dueDate));
	paidIso = $derived(parseDate(this.paidDate));
	vatLines = $derived<ReadLine[] | null>(this.sum === null ? null : this.amounts.map((one) => [one.net!, one.rate, one.vat!]));
	/** Signed: a credit note gives everything back. Lines that aren't complete count as nothing. */
	summary = $derived.by(() => {
		const sign = this.type === 'credit_note' ? -1 : 1;
		const lines = this.amounts.map((one) => ({
			net: sign * (one.net ?? 0), rate: one.rate, vat: sign * (one.vat ?? 0), deductible: one.deductible ?? 0
		}));
		return summary(this.direction, this.treatment, lines);
	});

	/** VAT of another country, or no VAT at all: nothing to deduct in Belgium, whatever the category. */
	get defaultDeductible(): number {
		if (this.treatment === 'exempt') return 0;
		// What was used last for this contact, as long as it's about the same category.
		if (this.category === (this.base.category ?? '') && this.base.deductible !== null) return this.base.deductible;
		return this.categories.find((one) => one.key === this.category)?.deductible ?? 10000;
	}

	/** Which invoice this is. Another number or supplier makes the server look again. */
	identity = $derived(JSON.stringify([this.name.trim(), this.vatNumber.trim(), this.number.trim()]));
	late = $derived.by(() => this.paidIso !== null && this.paidIso > this.today);

	/** The fields that still need a value, and where to type it. */
	needed = $derived.by(() =>
		[
			{ field: 'party_name', missing: !this.name.trim() },
			{ field: 'invoice_date', missing: !this.invoiceIso },
			{ field: 'due_date', missing: !!this.dueDate.trim() && !this.dueIso },
			{ field: 'paid_date', missing: !!this.paidDate.trim() && !this.paidIso },
			{ field: 'category', missing: !this.category },
			{ field: 'total', missing: this.printed ? this.totalCents === null || this.totalCents < 0 : this.sum !== null && this.sum < 0, id: this.printed ? 'total' : 'line-0-total' },
			{ field: 'vat_lines', missing: this.amounts.some((one) => one.net === null || one.vat === null || one.deductible === null), id: 'line-0-net' }
		].filter((one) => one.missing)
	);
	missing = (field: string) => this.needed.some((one) => one.field === field);

	/** What the API gets. */
	values = $derived({
		direction: this.direction,
		type: this.type,
		name: this.name,
		vat_number: this.vatNumber,
		country: this.country || null,
		invoice_number: this.number,
		invoice_date: this.invoiceIso,
		due_date: this.dueIso,
		paid_date: this.paidIso,
		category: this.category,
		vat_treatment: this.treatment,
		currency: 'EUR',
		note: this.note,
		lines: this.amounts,
		total: this.totalCents
	});

	// --- Amounts that follow from others
	/** Without VAT on the invoice, the rate is only the Belgian one that the buyer declares. */
	#charged = (one: Line) => (isForeign(this.treatment) || this.treatment === 'exempt' && one.rate === '0' ? 0 : Number(one.rate));
	#cents = (one: Line) => ({ net: parseAmount(one.net), vat: parseAmount(one.vat), total: parseAmount(one.total) });

	#solve(one: Line, except?: AmountName) {
		const cents = this.#cents(one);
		if (except && cents[except] === null) return; // half an amount, or none: nothing follows from it yet
		const solved = solve(cents, this.#charged(one), one.typed);
		for (const name of ['net', 'vat', 'total'] as const) {
			if (name !== except && solved[name] !== null && solved[name] !== cents[name]) one[name] = plain(solved[name]);
		}
	}

	/** While an amount is being typed, the others follow. */
	typing(one: Line, name: AmountName) {
		one.typed[name] = !!one[name].trim();
		if (one.typed[name]) this.#solve(one, name);
	}

	/** An amount that was emptied is worked out again. */
	left(one: Line, name: AmountName) {
		if (!one[name].trim()) this.#solve(one);
	}

	chooseRate = (one: Line) => this.#solve(one);

	/** What the user is told about a line, without anything being replaced. */
	advice = (one: Line) => advice(this.#cents(one), this.#charged(one), one.typed);

	/** The user agrees with the worked-out value. */
	follow(one: Line) {
		const kind = this.advice(one)?.kind;
		if (kind) one.typed[({ sum: 'total', vat: 'vat', split: 'net' } as const)[kind]] = false;
		this.#solve(one);
	}

	addLine() {
		const rate = this.treatment === 'exempt' || (isForeign(this.treatment) && this.direction === 'in') ? 0 : 2100;
		this.lines.push(this.#line({ net: null, rate, vat: null }));
	}

	// --- Changes that lead to others
	#adjustRates(treatmentChanged: boolean) {
		for (const one of this.lines) {
			const printed = one.given || one.typed.vat;
			if (printed && parseAmount(one.vat)) continue; // VAT was charged: its rate stays
			const foreign = isForeign(this.treatment);
			if (this.treatment === 'exempt' || (foreign && this.direction === 'in')) one.rate = '0';
			else if (foreign && one.rate === '0') one.rate = '2100';
			else if (!foreign && treatmentChanged) one.rate = printed ? '0' : one.rate === '0' ? '2100' : one.rate;
			if (!printed) this.#solve(one);
		}
	}

	#resetDeductible() {
		const text = percent(this.defaultDeductible);
		for (const one of this.lines) if (!one.typed.deductible) one.deductible = text;
	}

	#treat(wanted: string) {
		if (wanted === this.treatment) return false;
		this.treatment = wanted;
		this.#adjustRates(true);
		return true;
	}

	chooseDirection = () => this.#adjustRates(false);

	/** Insurance is exempt. Says whether the treatment changed with the category. */
	chooseCategory(): boolean {
		const insured = this.category === 'insurance' && this.category !== this.base.category;
		const changed = !this.treatmentChosen && this.#treat(insured ? 'exempt' : this.base.vat_treatment);
		this.#resetDeductible();
		return changed;
	}

	chooseTreatment() {
		this.treatmentChosen = true;
		this.#adjustRates(true);
		this.#resetDeductible();
	}

	/** The document was sent instead of received, or the other way round: what is proposed changes with it. */
	chooseBase(base: Base, categoryToo: boolean) {
		this.base = base;
		if (categoryToo) this.category = base.category ?? '';
		if (!this.treatmentChosen) this.#treat(base.vat_treatment);
		this.#adjustRates(false);
		this.#resetDeductible();
	}

	chooseContact(contact: Contact) {
		this.name = contact.name;
		this.vatNumber = contact.vat_number ?? '';
		this.country = contact.country ?? '';
		this.base = { category: contact.category, vat_treatment: contact.vat_treatment ?? 'belgium', deductible: contact.deductible };
		if (contact.category) this.category = contact.category;
		this.treatmentChosen = false;
		this.#treat(this.base.vat_treatment);
		this.#resetDeductible();
	}
}
