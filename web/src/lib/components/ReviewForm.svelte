<script lang="ts">
	import { untrack } from 'svelte';
	import { enhance } from '$app/forms';
	import AmountLines from '#lib/components/AmountLines.svelte';
	import Ask from '#lib/components/Ask.svelte';
	import BeforeStart from '#lib/components/BeforeStart.svelte';
	import Control from '#lib/components/Control.svelte';
	import DocumentView from '#lib/components/DocumentView.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import Sides from '#lib/components/Sides.svelte';
	import {
		countries, fieldName, isRead, OPTIONAL, PARTY, problemText, question, TREATMENTS, TYPES,
		type Direction, type FieldName, type Known, type Place, type Question, type ReadLine, type Review
	} from '#lib/documents.ts';
	import { isForeign } from '#lib/amounts.ts';
	import { EntryForm } from '#lib/entry-form.svelte.ts';
	import { formatAmount, formatDate, formatQuarter, MINUS } from '#lib/format.ts';
	import { categoryName, t, type Key } from '#lib/i18n/index.ts';

	interface Props {
		review: Review;
		today: string;
		result: { problem?: string; duplicate?: Known } | null;
	}

	let { review, today, result }: Props = $props();

	// What was read. The form starts from it, and is then the user's.
	const read = untrack(() => review);
	const value = (name: FieldName) => found[name].value;
	const readLines: [number | null, number, number | null][] = read.fields.vat_lines.value ?? [[null, 2100, null]];
	const form = untrack(() => {
		const value = (name: FieldName) => read.fields[name].value;
		const { suggestions } = read.sides[(value('direction') ?? 'out') as Direction];
		const selfDeclared = isForeign(suggestions.vat_treatment) && value('direction') !== 'in';
		return new EntryForm(
			{
				direction: value('direction') ?? 'out', type: value('doc_type') ?? 'invoice', name: value('party_name'), vat_number: value('vat_number'),
				country: value('country'), invoice_number: value('invoice_number'), invoice_date: value('invoice_date'), due_date: value('due_date'),
				paid_date: read.paid_date, category: suggestions.category, vat_treatment: suggestions.vat_treatment, total: value('total'),
				// Without VAT on the invoice, the Belgian rate is still needed for the VAT return.
				lines: readLines.map(([net, rate, vat]) => ({ net, rate: rate === 0 && selfDeclared ? 2100 : rate, vat, deductible: suggestions.deductible ?? undefined }))
			},
			{ categories: read.categories, base: suggestions, today, printed: true }
		);
	});

	/** The side that was chosen, with the other company as it was read for it. */
	const side = $derived(read.sides[form.direction]);
	const found = $derived({ ...read.fields, ...side.fields });
	const wherePrinted = $derived<Partial<Record<FieldName, Place | null>>>({ ...read.places, ...side.places });

	let confirmed = $state<Question[]>([]);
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

	const { net, vat, sum, totalCents } = $derived(form);
	const amount = (cents: number) => formatAmount(cents, { symbol: false });

	const now = $derived<Record<Question, unknown>>({
		direction: form.direction,
		party_name: form.name,
		vat_number: form.vatNumber,
		country: form.country,
		doc_type: form.type,
		invoice_number: form.number,
		invoice_date: form.invoiceIso,
		due_date: form.dueIso,
		vat_lines: form.vatLines,
		total: totalCents,
		currency: value('currency'),
		paid_date: form.paidIso,
		vat_treatment: form.treatment
	});
	const beforehand = untrack(() => now);
	/** The same before anything was changed. */
	const first = $derived({ ...beforehand, ...Object.fromEntries(PARTY.map((one) => [one, value(one) ?? ''])) } as typeof now);

	const proposed = untrack(() => form.direction);

	// --- Questions, one at a time
	const insured = $derived(form.category === 'insurance' && form.category !== side.suggestions.category && !form.treatmentChosen);
	const questions = $derived<Question[]>([
		...side.questions.filter((one) => one !== 'vat_treatment' || form.treatment === 'exempt'),
		...(insured && !side.questions.includes('vat_treatment') ? (['vat_treatment'] as const) : [])
	]);
	const left = $derived(questions.filter((one) => !confirmed.includes(one)));
	const asked = $derived<Question | undefined>(left[0]);
	const mark = $derived(focused ?? (asked && isRead(asked) ? asked : null));
	function changed(one: Question): boolean {
		const text = (what: unknown) => (one === 'vat_lines' ? JSON.stringify(what) : String(what ?? ''));
		return text(first[one]) !== text(now[one]);
	}
	/** Nothing was read for a field that a document can do without. */
	const absent = (one: Question) => OPTIONAL.includes(one) && isRead(one) && value(one) === null;

	function ask(one: Question): string {
		return absent(one) && !changing ? t(`questions.no_${one}` as Key) : question(one, now[one], form.direction);
	}

	function explanation(one: Question): string {
		if (one === 'vat_treatment') return t('review.insurance');
		if (one === 'paid_date') return t('review.paidAtOnce');
		if (absent(one)) return t('review.absent');
		if (one === 'currency' && value(one) === null) return t('review.noCurrency');
		const { raw, status, reasons } = found[one];
		if (one === 'direction' && !reasons.length) return t('reasons.unsure');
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

	function notPaid() {
		form.paidDate = '';
		confirm();
	}

	/** Typing a value in the form answers its question, once that field is left. */
	function settle(one: Question) {
		// Paid at once means on the date of the invoice, also when that date is corrected.
		if (one === 'invoice_date' && left.includes('paid_date') && form.invoiceIso) form.paidDate = form.invoiceDate;
		if (!left.includes(one) || !changed(one)) return;
		if (one === asked) changing = false;
		confirmed.push(one);
	}

	/** The words a value was read from, as long as it is still that value. */
	function note(one: FieldName): string | undefined {
		if (changed(one)) return undefined;
		const { raw, status } = found[one];
		const words = raw.split('\n').join(' … ');
		return words ? t(status === 'calculated' ? 'review.calculatedFrom' : 'review.readFrom', { words }) : undefined;
	}

	/** Those words in the document: beside the form, or over the whole window when there is no room beside it. */
	function reveal(one: FieldName) {
		const place = wherePrinted[one];
		if (!place) return;
		focused = one;
		if (beside?.visible()) beside.goTo(place);
		else open(place);
	}
	const revealer = (one: FieldName) => (review.available && wherePrinted[one] ? () => reveal(one) : undefined);

	function open(at: Place | null = null) {
		start = at;
		viewing = true;
		dialog.showModal();
	}

	// --- Changes that lead to others
	/** Another side is another company. What was typed stays, and everything else is proposed again. */
	let categoryChosen = false;
	let shown = form.direction;
	function chooseSide() {
		if (form.direction === shown) return;
		const before = read.sides[shown];
		shown = form.direction;
		const { fields, suggestions } = read.sides[shown];
		const names = { party_name: 'name', vat_number: 'vatNumber', country: 'country' } as const;
		for (const one of PARTY) {
			if (form[names[one]] !== (before.fields[one].value ?? '')) continue; // typed
			form[names[one]] = fields[one].value ?? '';
			confirmed = confirmed.filter((other) => other !== one);
		}
		if (!form.treatmentChosen) confirmed = confirmed.filter((one) => one !== 'vat_treatment');
		form.chooseBase(suggestions, !categoryChosen);
	}

	function answerSide(direction: Direction) {
		form.direction = direction;
		chooseSide();
		confirm();
	}

	/** The other side, for a direction that came from a known contact. */
	function switchSide() {
		form.direction = form.direction === 'in' ? 'out' : 'in';
		chooseSide();
	}

	function chooseCategory() {
		categoryChosen = true;
		if (form.chooseCategory()) confirmed = confirmed.filter((one) => one !== 'vat_treatment');
	}

	function chooseTreatment() {
		if (asked === 'vat_treatment') changing = false;
		form.chooseTreatment();
	}

	// --- Saving
	const identity = $derived(form.identity);
	/** The invoice as it was read, for the chosen side. */
	const readIdentity = $derived(JSON.stringify([value('party_name') ?? '', value('vat_number') ?? '', value('invoice_number') ?? '']));
	const duplicate = $derived.by(() => {
		if (result?.duplicate && sent === identity) return result.duplicate;
		const known = side.duplicate;
		return known && (known.reason === 'file' || identity === readIdentity) ? known : null;
	});
	const duplicateOpen = $derived(!!duplicate && different !== identity);
	const openCount = $derived(left.length + (duplicateOpen ? 1 : 0));
	const known = $derived(
		[duplicate?.date && formatDate(duplicate.date), typeof duplicate?.total === 'number' && formatAmount(duplicate.total)].filter(Boolean).join(', ')
	);
	const needed = $derived(form.needed);
	const wrong = (field: string) => (tried && form.missing(field)) || (field === 'paid_date' && form.late);
	const unanswered = $derived(left.filter((one) => !isRead(one) || !changed(one)));
	const stop = $derived(
		needed.length
			? t('review.needed', { fields: needed.map((one) => fieldName(one.field)).join(', ') })
			: form.late
				? problemText('paid_future')
			: !form.addsUp
				? problemText('sum')
				: unanswered.length || duplicateOpen
					? problemText('unconfirmed')
					: null
	);

	const entry = $derived(JSON.stringify({ ...form.values, confirmed, duplicate_ok: different === identity }));

	function show(id: string) {
		editing = true;
		setTimeout(() => document.getElementById(id)?.focus()); // once the details are on the screen
	}

	const texts = (keys: readonly string[], group: string) => keys.map((one) => ({ value: one, label: t(`${group}.${one}` as Key) }));
	const places = [{ value: '', label: t('entry.none') }, ...countries(value('country'))];
</script>

{#snippet treatmentChoice(where: string)}
	<Control
		id="{where}vat_treatment"
		label={fieldName('vat_treatment')}
		bind:value={form.treatment}
		options={texts(TREATMENTS, 'treatments')}
		onfocus={() => (focused = null)}
		onchange={chooseTreatment}
	/>
{/snippet}

{#snippet paidOn(where: string)}
	<Control
		id="{where}paid_date"
		label={t('manual.paid')}
		bind:value={form.paidDate}
		placeholder={t('review.datePlaceholder')}
		wrong={wrong('paid_date')}
		note={form.late ? problemText('paid_future') : undefined}
		onfocus={() => (focused = null)}
		onchange={where ? undefined : () => settle('paid_date')}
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
		missing: found[one].status === 'missing',
		onfocus: () => (focused = one)
	})}
	{#if one === 'direction'}
		<Sides bind:direction={form.direction} name="{where}direction" onchange={() => { chooseSide(); settle('direction'); }} />
	{:else if one === 'party_name'}
		<Control {...common} bind:value={form.name} />
	{:else if one === 'vat_number'}
		<Control {...common} bind:value={form.vatNumber} maxlength={40} />
	{:else if one === 'country'}
		<Control {...common} bind:value={form.country} options={places} />
	{:else if one === 'doc_type'}
		<Control {...common} bind:value={form.type} options={texts(TYPES, 'types')} />
	{:else if one === 'invoice_number'}
		<Control {...common} bind:value={form.number} maxlength={100} />
	{:else if one === 'invoice_date'}
		<Control {...common} bind:value={form.invoiceDate} placeholder={t('review.datePlaceholder')} />
	{:else if one === 'due_date'}
		<Control {...common} bind:value={form.dueDate} placeholder={t('review.datePlaceholder')} />
	{:else if one === 'total'}
		<Control {...common} bind:value={form.total} numeric />
	{:else if one === 'vat_lines'}
		<AmountLines
			{form} {where} {tried}
			onfocus={(deductible) => (focused = deductible ? null : 'vat_lines')}
			note={where ? undefined : note('vat_lines')}
			onnote={revealer('vat_lines')}
		/>
	{/if}
{/snippet}

<h1 class="visually-hidden">{t('review.title')}</h1>
<p class="back"><a href="/add">{t('review.back')}</a></p>

<div class="review">
	<div class="entry">
		<div class="top">
			<p class="name">{form.name.trim() || t('review.newName')}</p>
			<p class="muted">
				{[t(form.direction === 'in' ? 'review.in' : 'review.out'), form.invoiceIso && formatQuarter(form.invoiceIso)].filter(Boolean).join(', ')}
			</p>
		</div>

		{#if review.wrong_currency}
			<Ask above={t('review.cantSave')} title={t('review.currency', { currency: review.wrong_currency })}><p>{t('review.currencyHelp')}</p></Ask>
		{:else}
			{#if totalCents !== null}
				<p class={['total', { long: form.total.length > 8 }]}>
					{form.type === 'credit_note' && totalCents ? `${MINUS}\u00a0${formatAmount(totalCents)}` : formatAmount(totalCents)}
				</p>
			{/if}
			<p class="muted" role="status">
				{#if net === null || vat === null || sum === null || totalCents === null}
					{t('review.noTotal')}
				{:else}
					<span class="sums">{t('review.sums', { net: amount(net), vat: amount(vat) })}</span>
					{form.addsUp ? t('review.addsUp') : t('review.off', { lines: amount(sum) })}
				{/if}
			</p>
		{/if}

		{#if review.known}
			<p class="known">
				{form.direction === proposed
					? t(proposed === 'in' ? 'review.knownIn' : 'review.knownOut', { name: review.known.name })
					: t(proposed === 'in' ? 'review.changedToOut' : 'review.changedToIn')}
				<button type="button" class="link" onclick={switchSide}>{t(form.direction === 'in' ? 'review.toOut' : 'review.toIn')}</button>
			</p>
		{/if}
		<BeforeStart date={form.invoiceIso} />

		{#if review.state === 'failed'}
			<p class="notice">{problemText(review.problem ?? 'heavy')}</p>
		{:else if !review.available}
			<div class="notice">
				<strong>{t('document.gone')}</strong>
				<p>{t('document.goneHelp')}</p>
			</div>
		{/if}

		{#if duplicate && duplicateOpen && asked !== 'direction' && !review.wrong_currency}
			<Ask above={openCount === 1 ? t('review.one') : t('review.many', { count: openCount })} title={known ? t('review.duplicate', { known }) : t('review.duplicateUnknown')}>
				<p>
					{t(duplicate.reason === 'file' ? 'review.duplicateFile' : 'review.duplicateNumber')}
					{#if duplicate.kind === 'entry'}<a href="/entries/{duplicate.id}" target="_blank">{t('add.seeEntry')}</a>{/if}
				</p>
				{#snippet choices()}
					<button type="button" class="button yes" onclick={() => (different = identity)}>{t('review.different')}</button>
					<form method="POST" action="?/discard" use:enhance><button class="button quiet danger">{t('review.discardThis')}</button></form>
				{/snippet}
			</Ask>
		{:else if asked && !review.wrong_currency}
			<Ask above={openCount === 1 ? t('review.one') : t('review.many', { count: openCount })} title={ask(asked)}>
				<p>{explanation(asked)}</p>
				{#if changing}
					<div class="change">
						{#if asked === 'vat_treatment'}{@render treatmentChoice('ask-')}{:else if asked === 'paid_date'}{@render paidOn('ask-')}{:else}{@render field(asked, 'ask-')}{/if}
					</div>
				{/if}
				{#snippet choices()}
					{#if asked === 'direction'}
						{#each ['in', 'out'] as const as one (one)}
							<button type="button" class={['button', proposed === one ? 'yes' : 'quiet']} onclick={() => answerSide(one)}>{t(one === 'in' ? 'review.sent' : 'review.received')}</button>
						{/each}
					{:else}
						<button type="button" class="button yes" onclick={confirm}>
							{t(changing ? 'review.use' : absent(asked) ? 'review.none' : 'review.yes')}
						</button>
						{#if !changing && asked !== 'currency'}
							<button type="button" class="button quiet" onclick={() => (changing = true)}>
								{t(absent(asked) ? 'review.addIt' : ['due_date', 'invoice_date', 'paid_date'].includes(asked) ? 'review.changeDate' : 'review.change')}
							</button>
						{/if}
						{#if asked === 'paid_date'}<button type="button" class="button quiet" onclick={notPaid}>{t('payment.unpaid')}</button>{/if}
					{/if}
				{/snippet}
			</Ask>
		{:else if (questions.length || duplicate) && !review.wrong_currency}
			<p class="notice" role="status">{t('review.done')}</p>
		{/if}

		<dl class="summary">
			<div><dt>{fieldName('invoice_date')}</dt><dd>{form.invoiceDate || t('review.missing')}</dd></div>
			<div><dt>{fieldName('category')}</dt><dd>{form.category ? categoryName(form.category) : t('review.choose')}</dd></div>
			<div><dt>{t('review.vat')}</dt><dd>{t(`treatments.${form.treatment}` as Key)}</dd></div>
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
				{#each ['party_name', 'doc_type', 'invoice_number', 'invoice_date', 'due_date'] as const as one (one)}
					{@render field(one, '')}
				{/each}
				{@render paidOn('')}
				{@render field('vat_number', '')}
				<Control
					id="category"
					label={fieldName('category')}
					bind:value={form.category}
					options={read.categories.map((one) => ({ value: one.key, label: categoryName(one.key) }))}
					wrong={wrong('category')}
					note={form.category === 'taxes_contributions' ? t('manual.vatPayment') : undefined}
					onfocus={() => (focused = null)}
					onchange={chooseCategory}
				/>
				{@render treatmentChoice('')}
				{@render field('country', '')}
				{@render field('total', '')}
			</div>
			<h2>{t('review.amounts')}</h2>
			{@render field('vat_lines', '')}
			<Control id="note" label={t('manual.optional', { field: fieldName('note') })} bind:value={form.note} multiline maxlength={2000} onfocus={() => (focused = null)} />
		</div>
		{#if form.summary.due}
			{const { due, back } = $derived(form.summary)}
			<p class="muted">
				{due === back
					? t('review.cancels', { vat: formatAmount(Math.abs(due)) })
					: t('review.due', { vat: formatAmount(Math.abs(due)), back: formatAmount(Math.abs(back)) })}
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
			<form method="POST" action="?/discard" use:enhance><button class="button quiet danger">{t('review.discard')}</button></form>
		</div>
	</div>

	<aside><DocumentView bind:this={beside} {review} places={wherePrinted} {mark} onfull={() => open()} /></aside>
</div>

<dialog bind:this={dialog} onclose={() => (viewing = false)} aria-label={t('review.view')}>
	{#if viewing}<DocumentView {review} places={wherePrinted} {mark} {start} onclose={() => dialog.close()} />{/if}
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
		top: calc(var(--header) + 14px);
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

	.top + :global(.ask) {
		margin-top: 0.9rem;
	}

	.change {
		padding-top: 0.8rem;
	}

	.save {
		display: flex;
		flex-wrap: wrap;
		gap: 0.7rem;
	}

	.back,
	.summary,
	.links {
		display: none;
	}

	.known {
		overflow-wrap: anywhere;
	}

	.known .link {
		margin-left: 0.4rem;
	}

	.links .link,
	.back a {
		font-weight: 700;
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
