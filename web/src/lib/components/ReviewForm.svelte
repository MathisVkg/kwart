<script lang="ts">
	import { untrack } from 'svelte';
	import { enhance } from '$app/forms';
	import Control from '#lib/components/Control.svelte';
	import DocumentView from '#lib/components/DocumentView.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import {
		countries, fieldName, OPTIONAL, problemText, question, RATES, share, TREATMENTS, TYPES,
		type Direction, type FieldName, type Known, type Place, type Question, type ReadLine, type Review
	} from '#lib/documents.ts';
	import { formatAmount, formatDate, formatPercent, formatQuarter, MINUS, parseAmount, parseDate, parsePercent } from '#lib/format.ts';
	import { categoryName, t, type Key } from '#lib/i18n/index.ts';

	interface Props {
		review: Review;
		result: { problem?: string; duplicate?: Known } | null;
	}

	let { review, result }: Props = $props();

	// What was read. The form starts from it, and is then the user's.
	const read = untrack(() => review);
	const plain = (cents: number | null) => (cents === null ? '' : formatAmount(cents, { symbol: false }).replace(/\u00a0/g, ''));
	const percent = (bp: number) => formatPercent(bp).slice(0, -1);
	const value = (name: FieldName) => read.fields[name].value;
	const date = (iso: string | null) => (iso ? formatDate(iso) : '');
	const foreign = (treatment: string) => treatment === 'reverse_charge_eu' || treatment === 'outside_eu';
	/** VAT of another country, or no VAT at all: nothing to deduct in Belgium, whatever the category. */
	function defaultDeductible(category: string, treatment: string): number {
		if (treatment === 'exempt') return 0;
		// What was used last for this contact, as long as it's about the same category.
		if (category === read.suggestions.category && read.suggestions.deductible !== null) return read.suggestions.deductible;
		return read.categories.find((one) => one.key === category)?.deductible ?? 10000;
	}

	interface Line {
		key: number;
		net: string;
		rate: string;
		vat: string;
		deductible: string;
		/** The deductible % was typed, so it no longer follows the category. */
		typed: boolean;
	}
	let key = 0;
	const line = (net: string, rate: number, vat: string, deductible: number): Line => ({
		key: ++key,
		net,
		rate: String(rate),
		vat,
		deductible: percent(deductible),
		typed: false
	});

	let direction = $state<Direction>(value('direction') ?? 'out');
	let type = $state<string>(value('doc_type') ?? 'invoice');
	let name = $state<string>(value('party_name') ?? '');
	let vatNumber = $state<string>(value('vat_number') ?? '');
	let country = $state<string>(value('country') ?? '');
	let number = $state<string>(value('invoice_number') ?? '');
	let invoiceDate = $state(date(value('invoice_date')));
	let dueDate = $state(date(value('due_date')));
	let category = $state(read.suggestions.category ?? '');
	let treatment = $state(read.suggestions.vat_treatment);
	let total = $state(plain(value('total')));

	const readLines: [number | null, number, number | null][] = value('vat_lines') ?? [[null, 2100, null]];
	const selfDeclared = foreign(read.suggestions.vat_treatment) && value('direction') !== 'in';
	const startDeductible = read.suggestions.deductible ?? defaultDeductible(read.suggestions.category ?? '', read.suggestions.vat_treatment);
	let lines = $state<Line[]>(
		// Without VAT on the invoice, the Belgian rate is still needed for the VAT return.
		readLines.map(([net, rate, vat]) => line(plain(net), rate === 0 && selfDeclared ? 2100 : rate, plain(vat), startDeductible))
	);

	let confirmed = $state<Question[]>([]);
	/** The suggested treatment follows the category, until another one is chosen by hand. */
	let treatmentChosen = $state(false);
	let changing = $state(false);
	let editing = $state(read.state === 'failed');
	let tried = $state(false);
	/** The invoice that was told to be a different one, and the one the server was last asked about. */
	let different = $state<string | null>(null);
	let sent = $state('');
	let saving = $state(false);
	let focused = $state<FieldName | null>(null);
	let viewing = $state(false);
	let dialog = $state<HTMLDialogElement>()!;
	let beside = $state<ReturnType<typeof DocumentView>>();
	let start = $state<Place | null>(null);

	// --- What is typed, as values. All sums are in whole cents.
	const amounts = $derived(
		lines.map((one) => ({
			net: parseAmount(one.net),
			rate: Number(one.rate),
			vat: parseAmount(one.vat),
			deductible: direction === 'in' ? 0 : parsePercent(one.deductible)
		}))
	);
	const totalCents = $derived(parseAmount(total));
	const net = $derived(amounts.every((one) => one.net !== null) ? amounts.reduce((sum, one) => sum + one.net!, 0) : null);
	const vat = $derived(amounts.every((one) => one.vat !== null) ? amounts.reduce((sum, one) => sum + one.vat!, 0) : null);
	const difference = $derived(net === null || vat === null || totalCents === null ? null : net + vat - totalCents);
	const addsUp = $derived(difference !== null && Math.abs(difference) <= 2);
	const invoiceIso = $derived(parseDate(invoiceDate));
	const dueIso = $derived(parseDate(dueDate));
	const amount = (cents: number) => formatAmount(cents, { symbol: false });

	const now = $derived<Record<Question, unknown>>({
		direction,
		party_name: name,
		vat_number: vatNumber,
		country,
		doc_type: type,
		invoice_number: number,
		invoice_date: invoiceIso,
		due_date: dueIso,
		vat_lines: net !== null && vat !== null ? amounts.map((one) => [one.net, one.rate, one.vat] as ReadLine) : null,
		total: totalCents,
		currency: value('currency'),
		vat_treatment: treatment
	});
	/** The same before anything was changed. */
	const first = untrack(() => now);

	// --- Questions, one at a time
	const insured = $derived(category === 'insurance' && category !== read.suggestions.category && !treatmentChosen);
	const questions = $derived<Question[]>([
		...read.questions.filter((one) => one !== 'vat_treatment' || treatment === 'exempt'),
		...(insured && !read.questions.includes('vat_treatment') ? (['vat_treatment'] as const) : [])
	]);
	const left = $derived(questions.filter((one) => !confirmed.includes(one)));
	const asked = $derived<Question | undefined>(left[0]);
	const mark = $derived(focused ?? (asked && asked !== 'vat_treatment' ? asked : null));
	function changed(one: Question): boolean {
		const text = (what: unknown) => (one === 'vat_lines' ? JSON.stringify(what) : String(what ?? ''));
		return text(first[one]) !== text(now[one]);
	}
	/** Nothing was read for a field that a document can do without. */
	const absent = (one: Question) => OPTIONAL.includes(one) && one !== 'vat_treatment' && value(one) === null;

	function ask(one: Question): string {
		return absent(one) && !changing ? t(`questions.no_${one}` as Key) : question(one, now[one], direction);
	}

	function explanation(one: Question): string {
		if (one === 'vat_treatment') return t('review.insurance');
		if (absent(one)) return t('review.absent');
		if (one === 'currency' && value(one) === null) return t('review.noCurrency');
		const { raw, status, reasons } = read.fields[one];
		const words = raw.split('\n')[0];
		if (status === 'calculated' && words) return t('review.workedOut', { words });
		const why = reasons.includes('no_vat') ? ['no_vat'] : reasons.slice(0, 2);
		if (one === 'due_date' && why[0] === 'calculated' && value(one) === value('invoice_date')) return t('review.paid');
		return why.map((reason) => t(`reasons.${reason}` as Key)).join(' ');
	}

	function confirm() {
		if (asked) confirmed.push(asked);
		changing = false;
		focused = null;
	}

	/** Typing a value in the form answers its question, once that field is left. */
	function settle(one: Question) {
		if (!left.includes(one) || !changed(one)) return;
		if (one === asked) changing = false;
		confirmed.push(one);
	}

	/** The words a value was read from, as long as it is still that value. */
	function note(one: FieldName): string | undefined {
		if (changed(one)) return undefined;
		const { raw, status } = read.fields[one];
		const words = raw.split('\n').join(' … ');
		return words ? t(status === 'calculated' ? 'review.calculatedFrom' : 'review.readFrom', { words }) : undefined;
	}

	/** Those words in the document: beside the form, or over the whole window when there is no room beside it. */
	function reveal(one: FieldName) {
		const place = read.places[one];
		if (!place) return;
		focused = one;
		if (beside?.visible()) beside.goTo(place);
		else open(place);
	}
	const revealer = (one: FieldName) => (review.available && read.places[one] ? () => reveal(one) : undefined);

	function open(at: Place | null = null) {
		start = at;
		viewing = true;
		dialog.showModal();
	}

	// --- Changes that lead to others
	function chooseCategory() {
		const wanted = category === 'insurance' && category !== read.suggestions.category ? 'exempt' : read.suggestions.vat_treatment;
		if (!treatmentChosen && wanted !== treatment) {
			treatment = wanted;
			confirmed = confirmed.filter((one) => one !== 'vat_treatment');
			adjustLines();
		}
		resetDeductible();
	}

	function resetDeductible() {
		const text = percent(defaultDeductible(category, treatment));
		for (const one of lines) if (!one.typed) one.deductible = text;
	}

	function chooseTreatment() {
		if (asked === 'vat_treatment') changing = false;
		treatmentChosen = true;
		resetDeductible();
		adjustLines();
	}

	function adjustLines() {
		for (const one of lines) {
			if (foreign(treatment) && direction === 'out' && one.rate === '0') one.rate = '2100';
			else if (!foreign(treatment) && one.rate === '2100' && parseAmount(one.vat) === 0) one.rate = '0';
		}
	}

	function computeVat(one: Line) {
		const cents = parseAmount(one.net);
		if (cents !== null) one.vat = plain(foreign(treatment) ? 0 : share(cents, Number(one.rate)));
	}

	const rates = (one: Line) =>
		[...new Set([...RATES, Number(one.rate)])].sort((a, b) => a - b).map((bp) => ({ value: String(bp), label: formatPercent(bp) }));

	// The Belgian VAT that the buyer declares when the seller charges none.
	const own = $derived(foreign(treatment) && direction === 'out' ? amounts.map((one) => share(one.net ?? 0, one.rate)) : []);
	const due = $derived(own.reduce((sum, cents) => sum + cents, 0));
	const back = $derived(own.reduce((sum, cents, i) => sum + share(cents, amounts[i].deductible ?? 0), 0));

	// --- Saving
	/** Which invoice this is. Another number or supplier makes the server look again. */
	const identity = $derived(JSON.stringify([name.trim(), vatNumber.trim(), number.trim()]));
	const firstIdentity = untrack(() => identity);
	const duplicate = $derived.by(() => {
		if (result?.duplicate && sent === identity) return result.duplicate;
		return review.duplicate && (review.duplicate.reason === 'file' || identity === firstIdentity) ? review.duplicate : null;
	});
	const duplicateOpen = $derived(!!duplicate && different !== identity);
	const openCount = $derived(left.length + (duplicateOpen ? 1 : 0));
	const known = $derived(
		[duplicate?.date && formatDate(duplicate.date), typeof duplicate?.total === 'number' && formatAmount(duplicate.total)].filter(Boolean).join(', ')
	);
	/** The fields that still need a value, and where to type it. */
	const needed = $derived(
		[
			{ field: 'party_name', missing: !name.trim() },
			{ field: 'invoice_date', missing: !invoiceIso },
			{ field: 'due_date', missing: !!dueDate.trim() && !dueIso },
			{ field: 'category', missing: !category },
			{ field: 'total', missing: totalCents === null || totalCents < 0 },
			{ field: 'vat_lines', missing: amounts.some((one) => one.net === null || one.vat === null || one.deductible === null), id: 'line-0-net' }
		].filter((one) => one.missing)
	);
	const wrong = (field: string) => tried && needed.some((one) => one.field === field);
	const unanswered = $derived(left.filter((one) => one === 'vat_treatment' || !changed(one)));
	const stop = $derived(
		needed.length
			? t('review.needed', { fields: needed.map((one) => fieldName(one.field)).join(', ') })
			: !addsUp
				? problemText('sum')
				: unanswered.length || duplicateOpen
					? problemText('unconfirmed')
					: null
	);

	const entry = $derived(
		JSON.stringify({
			direction,
			type,
			name,
			vat_number: vatNumber,
			country: country || null,
			invoice_number: number,
			invoice_date: invoiceIso,
			due_date: dueIso,
			category,
			vat_treatment: treatment,
			currency: 'EUR',
			lines: amounts,
			total: totalCents,
			confirmed,
			duplicate_ok: different === identity
		})
	);

	function show(id: string) {
		editing = true;
		setTimeout(() => document.getElementById(id)?.focus()); // once the details are on the screen
	}

	const texts = (keys: readonly string[], group: string) => keys.map((one) => ({ value: one, label: t(`${group}.${one}` as Key) }));
	const places = [{ value: '', label: t('entry.none') }, ...countries(value('country'))];
</script>

{#snippet amountRows(where: string)}
	<div class="lines">
		{#each lines as one, i (one.key)}
			<fieldset>
				<legend class="visually-hidden">{t('review.line', { number: i + 1 })}</legend>
				<div class={['line', { short: direction === 'in' }]}>
					<Control
						id="{where}line-{i}-net"
						label={t('review.net')}
						bind:value={one.net}
						numeric
						wrong={tried && amounts[i].net === null}
						onfocus={() => (focused = 'vat_lines')}
						onchange={() => computeVat(one)}
					/>
					<Control
						id="{where}line-{i}-rate"
						label={t('review.rate')}
						bind:value={one.rate}
						options={rates(one)}
						onfocus={() => (focused = 'vat_lines')}
						onchange={() => computeVat(one)}
					/>
					<Control
						id="{where}line-{i}-vat"
						label={t('review.vat')}
						bind:value={one.vat}
						numeric
						wrong={tried && amounts[i].vat === null}
						onfocus={() => (focused = 'vat_lines')}
					/>
					{#if direction === 'out'}
						<Control
							id="{where}line-{i}-deductible"
							label={t('review.deductiblePercent')}
							bind:value={one.deductible}
							numeric
							wrong={tried && amounts[i].deductible === null}
							onfocus={() => (focused = null)}
							oninput={() => (one.typed = true)}
						/>
					{/if}
					{#if lines.length > 1}
						<button type="button" class="link remove" aria-label={t('review.removeLine', { number: i + 1 })} onclick={() => lines.splice(i, 1)}>
							<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15" /></svg>
						</button>
					{/if}
				</div>
			</fieldset>
		{/each}
		{#if !where && note('vat_lines')}
			{const words = $derived(note('vat_lines'))}
			{const go = $derived(revealer('vat_lines'))}
			<p class="source">
				{#if go}<button type="button" class="link" onclick={go}>{words}</button>{:else}{words}{/if}
			</p>
		{/if}
		<div>
			<button type="button" class="link more" onclick={() => lines.push(line('', 2100, '', defaultDeductible(category, treatment)))}>
				{t('review.addLine')}
			</button>
		</div>
	</div>
{/snippet}

{#snippet sides(where: string)}
	<fieldset class="sides">
		<legend class="visually-hidden">{t('review.group')}</legend>
		{#each ['out', 'in'] as const as side (side)}
			<label class={{ on: direction === side }}>
				<input type="radio" name="{where}direction" value={side} bind:group={direction} />
				{t(side === 'in' ? 'review.moneyIn' : 'review.moneyOut')}
			</label>
		{/each}
	</fieldset>
{/snippet}

{#snippet treatmentChoice(where: string)}
	<Control
		id="{where}vat_treatment"
		label={fieldName('vat_treatment')}
		bind:value={treatment}
		options={texts(TREATMENTS, 'treatments')}
		onfocus={() => (focused = null)}
		onchange={chooseTreatment}
	/>
{/snippet}

{#snippet field(one: FieldName, where: string)}
	{const common = $derived({
		id: where + one,
		label: fieldName(one),
		note: where ? undefined : note(one),
		onnote: revealer(one),
		onchange: where ? undefined : () => settle(one),
		wrong: wrong(one),
		missing: read.fields[one].status === 'missing',
		onfocus: () => (focused = one)
	})}
	{#if one === 'direction'}
		{@render sides(where)}
	{:else if one === 'party_name'}
		<Control {...common} bind:value={name} />
	{:else if one === 'vat_number'}
		<Control {...common} bind:value={vatNumber} maxlength={40} />
	{:else if one === 'country'}
		<Control {...common} bind:value={country} options={places} />
	{:else if one === 'doc_type'}
		<Control {...common} bind:value={type} options={texts(TYPES, 'types')} />
	{:else if one === 'invoice_number'}
		<Control {...common} bind:value={number} maxlength={100} />
	{:else if one === 'invoice_date'}
		<Control {...common} bind:value={invoiceDate} placeholder={t('review.datePlaceholder')} />
	{:else if one === 'due_date'}
		<Control {...common} bind:value={dueDate} placeholder={t('review.datePlaceholder')} />
	{:else if one === 'total'}
		<Control {...common} bind:value={total} numeric />
	{:else if one === 'vat_lines'}
		{@render amountRows(where)}
	{/if}
{/snippet}

<h1 class="visually-hidden">{t('review.title')}</h1>
<p class="back"><a href="/add">{t('review.back')}</a></p>

<div class="review">
	<div class="entry">
		<div class="top">
			<p class="name">{name.trim() || t('review.newName')}</p>
			<p class="muted">
				{[t(direction === 'in' ? 'review.in' : 'review.out'), invoiceIso && formatQuarter(invoiceIso)].filter(Boolean).join(', ')}
			</p>
		</div>

		{#if review.wrong_currency}
			<section class="ask">
				<h2>{t('review.currency', { currency: review.wrong_currency })}</h2>
				<p>{t('review.currencyHelp')}</p>
			</section>
		{:else}
			{#if totalCents !== null}
				<p class={['total', { long: total.length > 8 }]}>
					{type === 'credit_note' && totalCents ? `${MINUS}\u00a0${formatAmount(totalCents)}` : formatAmount(totalCents)}
				</p>
			{/if}
			<p class="muted" role="status">
				{#if net === null || vat === null || totalCents === null}
					{t('review.noTotal')}
				{:else}
					<span class="sums">{t('review.sums', { net: amount(net), vat: amount(vat) })}</span>
					{addsUp ? t('review.addsUp') : t('review.off', { lines: amount(net + vat) })}
				{/if}
			</p>
		{/if}

		{#if review.state === 'failed'}
			<p class="notice">{problemText(review.problem ?? 'heavy')}</p>
		{:else if !review.available}
			<div class="notice">
				<strong>{t('document.gone')}</strong>
				<p>{t('document.goneHelp')}</p>
			</div>
		{/if}

		{#if duplicate && duplicateOpen && !review.wrong_currency}
			<section class="ask" aria-live="polite">
				<p>{openCount === 1 ? t('review.one') : t('review.many', { count: openCount })}</p>
				<h2>{known ? t('review.duplicate', { known }) : t('review.duplicateUnknown')}</h2>
				<p>
					{t(duplicate.reason === 'file' ? 'review.duplicateFile' : 'review.duplicateNumber')}
					{#if duplicate.kind === 'entry'}<a href="/entries/{duplicate.id}" target="_blank">{t('add.seeEntry')}</a>{/if}
				</p>
				<div class="choices">
					<button type="button" class="button yes" onclick={() => (different = identity)}>{t('review.different')}</button>
					<form method="POST" action="?/discard" use:enhance><button class="button other">{t('review.discardThis')}</button></form>
				</div>
			</section>
		{:else if asked && !review.wrong_currency}
			<section class="ask" aria-live="polite">
				<p>{openCount === 1 ? t('review.one') : t('review.many', { count: openCount })}</p>
				<h2>{ask(asked)}</h2>
				<p>{explanation(asked)}</p>
				{#if changing}
					<div class="change">
						{#if asked === 'vat_treatment'}{@render treatmentChoice('ask-')}{:else}{@render field(asked, 'ask-')}{/if}
					</div>
				{/if}
				<div class="choices">
					<button type="button" class="button yes" onclick={confirm}>
						{t(changing ? 'review.use' : absent(asked) ? 'review.none' : 'review.yes')}
					</button>
					{#if !changing && asked !== 'currency'}
						<button type="button" class="button other" onclick={() => (changing = true)}>
							{t(absent(asked) ? 'review.addIt' : asked === 'due_date' || asked === 'invoice_date' ? 'review.changeDate' : 'review.change')}
						</button>
					{/if}
				</div>
			</section>
		{:else if (questions.length || duplicate) && !review.wrong_currency}
			<p class="notice" role="status">{t('review.done')}</p>
		{/if}

		<dl class="summary">
			<div><dt>{fieldName('invoice_date')}</dt><dd>{invoiceDate || t('review.missing')}</dd></div>
			<div><dt>{fieldName('category')}</dt><dd>{category ? categoryName(category) : t('review.choose')}</dd></div>
			<div><dt>{t('review.vat')}</dt><dd>{t(`treatments.${treatment}` as Key)}</dd></div>
		</dl>
		<div class="links">
			<button type="button" class="link" onclick={() => open()}>{t('review.view')}</button>
			<button type="button" class="link" aria-expanded={editing} onclick={() => (editing = !editing)}>
				{t(editing ? 'review.hide' : 'review.edit')}
			</button>
		</div>

		<div class={['details', { editing }]}>
			{@render field('direction', '')}
			<div class="fields">
				{#each ['party_name', 'doc_type', 'invoice_number', 'invoice_date', 'due_date', 'vat_number'] as const as one (one)}
					{@render field(one, '')}
				{/each}
				<Control
					id="category"
					label={fieldName('category')}
					bind:value={category}
					options={read.categories.map((one) => ({ value: one.key, label: categoryName(one.key) }))}
					wrong={wrong('category')}
					onfocus={() => (focused = null)}
					onchange={chooseCategory}
				/>
				{@render treatmentChoice('')}
				{@render field('country', '')}
				{@render field('total', '')}
			</div>
			<h2>{t('review.amounts')}</h2>
			{@render field('vat_lines', '')}
		</div>
		{#if due}
			<p class="muted">
				{due === back
					? t('review.cancels', { vat: formatAmount(due) })
					: t('review.due', { vat: formatAmount(due), back: formatAmount(back) })}
			</p>
		{/if}

		<Problem text={tried && stop ? stop : result?.problem} />

		<div class="save">
			{#if !review.wrong_currency}
				<form
					method="POST"
					action="?/save"
					use:enhance={({ cancel }) => {
						tried = true;
						if (stop || saving) {
							cancel();
							if (needed.length) show(needed[0].id ?? needed[0].field);
							return;
						}
						saving = true;
						sent = identity;
						return async ({ update }) => {
							await update({ reset: false });
							saving = false;
						};
					}}
				>
					<input type="hidden" name="entry" value={entry} />
					<button class="button">{t('review.save')}</button>
				</form>
			{/if}
			<form method="POST" action="?/discard" use:enhance><button class="button quiet">{t('review.discard')}</button></form>
		</div>
	</div>

	<aside><DocumentView bind:this={beside} {review} {mark} onfull={() => open()} /></aside>
</div>

<dialog bind:this={dialog} onclose={() => (viewing = false)} aria-label={t('review.view')}>
	{#if viewing}<DocumentView {review} {mark} {start} onclose={() => dialog.close()} />{/if}
</dialog>

<style>
	.review {
		display: grid;
		grid-template-columns: minmax(0, 666fr) minmax(0, 478fr);
		align-items: start;
		gap: 56px;
	}

	.entry {
		display: grid;
		gap: 1.3rem;
	}

	aside {
		position: sticky;
		top: 14px;
	}

	.top {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 1.5rem;
		margin-bottom: -0.9rem;
	}

	.top .muted {
		white-space: nowrap;
	}

	.name {
		font-size: 1.5rem;
		font-weight: 700;
		letter-spacing: -0.02em;
		line-height: 1.2;
		overflow-wrap: anywhere;
	}

	.total {
		margin-bottom: -0.4rem;
		font-size: clamp(3.4rem, 6.9vw, 5.5rem);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1;
		letter-spacing: -0.04em;
	}

	.total.long {
		font-size: clamp(2.4rem, 5vw, 4.2rem);
	}

	/* Everything inside is dark on orange, in both themes. */
	.ask {
		--text: var(--ask-text);
		--text-muted: var(--ask-text);
		--line-strong: var(--ask-text);
		--out-text: var(--ask-text);
		--in-text: var(--ask-text);
		--action: var(--ask-text);
		--panel: var(--ask);
		display: grid;
		gap: 0.3rem;
		padding: 1.6rem 1.75rem;
		border-radius: 18px;
		background: var(--ask);
		color: var(--ask-text);
	}

	.top + .ask {
		margin-top: 0.9rem;
	}

	.ask h2 {
		font-size: clamp(1.5rem, 1.2rem + 1.2vw, 1.9rem);
		letter-spacing: -0.03em;
		overflow-wrap: anywhere;
	}

	.change {
		padding-top: 0.8rem;
	}

	.choices,
	.save {
		display: flex;
		flex-wrap: wrap;
		gap: 0.7rem;
	}

	.choices {
		margin-top: 1.1rem;
	}

	.yes {
		border-color: var(--ask-text);
		background: var(--ask-text);
		color: var(--ask-paper);
	}

	.other {
		border: 2px solid var(--ask-text);
		background: none;
		color: var(--ask-text);
	}

	.back,
	.summary,
	.links {
		display: none;
	}

	.links .link,
	.back a,
	.more {
		color: var(--in-text);
		font-weight: 700;
		text-decoration: underline;
		text-underline-offset: 2px;
	}

	.details {
		display: grid;
		gap: 1.3rem;
	}

	.details h2 {
		font-size: 1.06rem;
	}

	.fields {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 1.2rem 2rem;
	}

	fieldset {
		min-width: 0;
		margin: 0;
		padding: 0;
		border: 0;
	}

	.sides {
		display: grid;
		grid-template-columns: 1fr 1fr;
		justify-self: start;
		gap: 4px;
		width: fit-content;
		padding: 4px;
		border-radius: 12px;
		background: var(--panel);
	}

	.ask .sides {
		border: 1px solid var(--ask-text);
	}

	.sides label {
		position: relative;
		display: grid;
		place-items: center;
		min-height: 40px;
		padding: 0 1.2rem;
		border-radius: 9px;
		color: var(--text-muted);
	}

	.sides .on {
		background: var(--track);
		color: var(--text);
		font-weight: 700;
		outline: 1px solid var(--line-strong);
	}

	.ask .sides .on {
		background: var(--ask-text);
		color: var(--ask);
	}

	.sides input {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		margin: 0;
		opacity: 0;
		cursor: pointer;
	}

	.sides label:has(:focus-visible) {
		outline: 3px solid var(--in-text);
		outline-offset: 2px;
	}

	.lines {
		display: grid;
		gap: 0.9rem;
	}

	.line {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr)) 28px;
		align-items: end;
		gap: 0.8rem 1.2rem;
	}

	.line.short {
		grid-template-columns: repeat(3, minmax(0, 1fr)) 28px;
	}

	.remove {
		min-height: 44px;
		color: var(--text);
	}

	.remove svg {
		display: block;
		width: 20px;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
	}

	.source {
		color: var(--text-muted);
		font-size: 0.82rem;
		overflow-wrap: anywhere;
	}

	.source .link {
		padding: 0.15rem 0;
		text-align: left;
		text-decoration: underline;
		text-decoration-thickness: 1px;
		text-underline-offset: 2px;
	}

	.save .button {
		min-height: 50px;
	}

	dialog {
		width: 100%;
		max-width: 100%;
		height: 100%;
		max-height: 100%;
		padding: 12px 16px;
		border: 0;
		background: var(--bg);
		color: var(--text);
	}

	/* On a large screen, half for the document. */
	@media (min-width: 1200px) {
		.review {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
	}

	@media (max-width: 959px) {
		.review {
			gap: 32px;
		}

		.line,
		.line.short {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}

		.remove {
			justify-self: start;
		}
	}

	@media (max-width: 719px) {
		.review {
			grid-template-columns: minmax(0, 1fr);
		}

		aside,
		.top .muted,
		.sums {
			display: none;
		}

		.back {
			display: block;
			padding-block: 18px 26px;
		}

		.name {
			font-size: 1.25rem;
		}

		.total {
			font-size: clamp(3rem, 17vw, 4rem);
		}

		.total.long {
			font-size: clamp(2.1rem, 11.5vw, 2.9rem);
		}

		.choices {
			flex-direction: column;
			align-items: flex-start;
		}

		.summary {
			display: grid;
			margin: 0;
		}

		.summary div {
			display: flex;
			justify-content: space-between;
			gap: 1rem;
			padding-block: 0.62rem;
			border-bottom: 1px solid var(--line);
		}

		.summary div:last-child {
			border: 0;
		}

		dd {
			margin: 0;
			font-weight: 700;
			text-align: right;
		}

		.links {
			display: flex;
			justify-content: space-between;
		}

		.details:not(.editing) {
			display: none;
		}

		.save {
			display: grid;
		}

		.save .button {
			width: 100%;
			min-height: 53px;
		}
	}
</style>
