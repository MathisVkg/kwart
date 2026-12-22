<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import { enhance } from '$app/forms';
	import { beforeNavigate, goto } from '$app/navigation';
	import AmountLines from '#lib/components/AmountLines.svelte';
	import Ask from '#lib/components/Ask.svelte';
	import ContactField from '#lib/components/ContactField.svelte';
	import Control from '#lib/components/Control.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import Sides from '#lib/components/Sides.svelte';
	import { countries, fieldName, problemText, TREATMENTS, TYPES, type Known } from '#lib/documents.ts';
	import type { Choices, Entry } from '#lib/entries.ts';
	import { EntryForm } from '#lib/entry-form.svelte.ts';
	import { formatAmount, formatDate } from '#lib/format.ts';
	import { categoryName, t, type Key } from '#lib/i18n/index.ts';

	/** A new entry, or the correction of one. */
	interface Props {
		title: string;
		choices: Choices;
		today: string;
		entry?: Entry;
		result: { problem?: string; duplicate?: Known } | null;
		back: string;
	}
	let { title, choices, today, entry, result, back }: Props = $props();

	const form = untrack(() => {
		const sign = entry?.type === 'credit_note' ? -1 : 1; // typed as positive amounts
		const start = entry
			? { ...entry, total: undefined, lines: entry.lines.map((one) => ({ ...one, net: sign * one.net || 0, vat: sign * one.vat || 0 })) }
			: { direction: 'out' as const, type: 'invoice', vat_treatment: 'belgium', lines: [{ net: null, rate: 2100, vat: null }] };
		const base = {
			category: entry?.category ?? null,
			vat_treatment: entry?.vat_treatment ?? 'belgium',
			deductible: entry?.direction === 'out' ? entry.lines[0].deductible : null
		};
		return new EntryForm(start, { categories: choices.categories, base, today, printed: false });
	});

	const now = $derived(JSON.stringify([form.values, form.lines.map((one) => [one.net, one.vat, one.total]), form.paidDate, form.dueDate, form.invoiceDate]));
	const first = untrack(() => now);
	const dirty = $derived(now !== first);

	let tried = $state(false);
	let saving = $state(false);
	/** The invoice that was told to be a different one, and the one the server was last asked about. */
	let different = $state<string | null>(null);
	let sent = $state('');
	let element = $state<HTMLFormElement>()!;
	const duplicate = $derived(result?.duplicate && sent === form.identity && different !== form.identity ? result.duplicate : null);
	const known = $derived([duplicate?.date && formatDate(duplicate.date), typeof duplicate?.total === 'number' && formatAmount(duplicate.total)].filter(Boolean).join(', '));

	const stop = $derived(
		form.needed.length
			? t('review.needed', { fields: form.needed.map((one) => fieldName(one.field)).join(', ') })
			: form.late
				? problemText('paid_future')
				: form.lines.some((one) => form.advice(one)?.kind === 'sum')
					? problemText('sum')
					: null
	);
	const wrong = (field: string) => tried && form.missing(field);
	const optional = (field: string) => t('manual.optional', { field: fieldName(field) });
	const texts = (keys: readonly string[], group: string) => keys.map((one) => ({ value: one, label: t(`${group}.${one}` as Key) }));
	const places = untrack(() => [{ value: '', label: t('entry.none') }, ...countries(entry?.country)]);

	/** Spec 5.1, in the words of the user. */
	const rows = $derived.by(() => {
		const { net, vat, due, back, cost } = form.summary;
		if (form.direction === 'in') return [['aside', vat], ['yours', net]] as const;
		if (due || form.treatment === 'reverse_charge_eu' || form.treatment === 'outside_eu') return [['due', due], ['deducted', back], ['cost', cost]] as const;
		return form.treatment === 'exempt' ? ([['cost', cost]] as const) : ([['back', back], ['cost', cost]] as const);
	});

	// --- Leaving with something typed
	let leaving = $state<HTMLDialogElement>()!;
	let away: (() => void) | null = null;
	let allowed = false;
	beforeNavigate((navigation) => {
		if (!dirty || saving || allowed) return;
		navigation.cancel(); // when the page itself closes, the browser asks
		if (navigation.willUnload || !navigation.to) return;
		const { to, type } = navigation;
		away = type === 'popstate' ? () => history.go(navigation.delta) : () => goto(to.url);
		leaving.showModal();
	});
	function leave() {
		allowed = true;
		leaving.close();
		away?.();
	}
	onMount(() => {
		if (!entry) document.getElementById('party_name')?.focus({ preventScroll: true });
	});
</script>

<form
	class="manual"
	method="POST"
	bind:this={element}
	use:enhance={({ cancel, formData }) => {
		tried = true;
		if (stop || saving) {
			cancel();
			const id = form.needed[0]?.id ?? form.needed[0]?.field ?? (form.late ? 'paid_date' : null);
			if (id) document.getElementById(id)?.focus();
			return;
		}
		saving = true;
		sent = form.identity;
		formData.set('entry', JSON.stringify({ ...form.values, duplicate_ok: different === form.identity }));
		return async ({ update }) => {
			await update({ reset: false });
			saving = false;
		};
	}}
>
	<div class="typed">
		<div class="top">
			<h1>{title}</h1>
			<Sides bind:direction={form.direction} onchange={form.chooseDirection} />
		</div>
		<div class="fields">
			<ContactField
				{form}
				contacts={choices.contacts}
				label={t(form.direction === 'in' ? 'manual.client' : 'manual.supplier')}
				wrong={wrong('party_name')}
				note={entry?.others ? t(entry.others === 1 ? 'manual.other' : 'manual.others', { count: entry.others }) : undefined}
			/>
			<Control id="invoice_number" label={optional('invoice_number')} bind:value={form.number} maxlength={100} />
			<Control id="invoice_date" label={fieldName('invoice_date')} bind:value={form.invoiceDate} placeholder={t('review.datePlaceholder')} wrong={wrong('invoice_date')} />
			<Control id="due_date" label={optional('due_date')} bind:value={form.dueDate} placeholder={t('review.datePlaceholder')} wrong={wrong('due_date')} />
			<Control id="paid_date" label={t('manual.paid')} bind:value={form.paidDate} placeholder={t('review.datePlaceholder')} wrong={wrong('paid_date') || form.late} note={form.late ? problemText('paid_future') : undefined} />
			<Control id="doc_type" label={fieldName('doc_type')} bind:value={form.type} options={texts(TYPES, 'types')} note={form.type === 'credit_note' ? t('manual.credit') : undefined} />
			<Control
				id="category"
				label={fieldName('category')}
				bind:value={form.category}
				options={choices.categories.map((one) => ({ value: one.key, label: categoryName(one.key) }))}
				wrong={wrong('category')}
				onchange={() => form.chooseCategory()}
			/>
			<Control id="vat_treatment" label={fieldName('vat_treatment')} bind:value={form.treatment} options={texts(TREATMENTS, 'treatments')} onchange={() => form.chooseTreatment()} />
			<Control id="vat_number" label={optional('vat_number')} bind:value={form.vatNumber} maxlength={40} />
			<Control id="country" label={optional('country')} bind:value={form.country} options={places} />
		</div>
		<h2>{t('review.amounts')}</h2>
		<AmountLines {form} {tried} />
		<Control id="note" label={optional('note')} bind:value={form.note} multiline maxlength={2000} />
	</div>

	<div class="panel">
		<section aria-label={t('manual.summary')}>
			<p class="muted">{fieldName('total')}</p>
			<p class={['total', { long: Math.abs(form.summary.total) >= 1_000_000 }]}>{formatAmount(form.summary.total)}</p>
			<dl>
				{#each rows as [key, cents] (key)}<div><dt>{t(`manual.${key}`)}</dt><dd>{formatAmount(cents)}</dd></div>{/each}
			</dl>
		</section>
		{#if duplicate}
			<Ask title={known ? t('review.duplicate', { known }) : t('review.duplicateUnknown')}>
				<p>{t('review.duplicateNumber')} <a href="/entries/{duplicate.id}" target="_blank">{t('add.seeEntry')}</a></p>
				{#snippet choices()}
					<button type="button" class="button yes" onclick={() => { different = form.identity; element.requestSubmit(); }}>{t('review.different')}</button>
					<button type="button" class="button other" onclick={() => { sent = ''; document.getElementById('invoice_number')?.focus(); }}>{t('manual.check')}</button>
				{/snippet}
			</Ask>
		{:else}
			<Problem text={tried && stop ? stop : result?.duplicate ? null : result?.problem} />
			<button class="button">{t(entry ? 'manual.saveChanges' : 'manual.save')}</button>
			<a class="button quiet" href={back}>{t('manual.cancel')}</a>
		{/if}
	</div>
</form>

<dialog class="small" bind:this={leaving} aria-labelledby="leaving">
	<h2 id="leaving">{t('manual.leave')}</h2>
	<p>{t('manual.leaveHelp')}</p>
	<div class="choices">
		<!-- svelte-ignore a11y_autofocus -->
		<button type="button" class="button" autofocus onclick={() => leaving.close()}>{t('manual.stay')}</button>
		<button type="button" class="button quiet" onclick={leave}>{t('manual.leaveYes')}</button>
	</div>
</dialog>

<style>
	.manual {
		display: grid;
		grid-template-columns: minmax(0, 731fr) minmax(0, 405fr);
		align-items: start;
		gap: 64px;
	}

	.typed,
	.panel {
		display: grid;
		gap: 1.5rem;
	}

	.top {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 1rem 1.5rem;
	}

	.fields {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 1.3rem 2rem;
	}

	.panel {
		position: sticky;
		top: calc(var(--header) + 20px);
		gap: 0.9rem;
		padding: 28px;
		border-radius: 18px;
		background: var(--panel);
	}

	.total {
		font-size: clamp(2.4rem, 4.8vw, 3.9rem);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1.1;
		letter-spacing: -0.04em;
		white-space: nowrap;
	}

	.total.long {
		font-size: clamp(1.7rem, 3vw, 2.4rem);
	}

	dl {
		margin: 1rem 0 0.4rem;
	}

	dl div {
		display: flex;
		justify-content: space-between;
		gap: 1rem;
		padding-block: 0.65rem;
	}

	dl div + div {
		border-top: 1px solid var(--line);
	}

	dd {
		margin: 0;
		font-weight: 700;
		white-space: nowrap;
	}

	.panel > .button {
		min-height: 52px;
	}

	@media (max-width: 959px) {
		.manual {
			grid-template-columns: minmax(0, 1fr);
			gap: 32px;
		}

		.panel {
			position: static;
		}
	}

	@media (max-width: 719px) {
		.fields {
			grid-template-columns: minmax(0, 1fr);
		}

		.panel {
			padding: 22px 20px;
		}

		.total {
			font-size: 3rem;
		}
	}
</style>
