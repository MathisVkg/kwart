<script lang="ts">
	import Control from '#lib/components/Control.svelte';
	import { RATES } from '#lib/documents.ts';
	import type { EntryForm, Line } from '#lib/entry-form.svelte.ts';
	import { formatAmount, formatPercent } from '#lib/format.ts';
	import { t, type Key } from '#lib/i18n/index.ts';

	/** The amounts of an entry, one row per VAT rate. */
	interface Props {
		form: EntryForm;
		/** Before the ids, for a second copy on the same page. */
		where?: string;
		/** Saving was tried, so what is missing is marked. */
		tried: boolean;
		onfocus?: (deductible: boolean) => void;
		/** The words the amounts were read from, and what shows them in the document. */
		note?: string;
		onnote?: () => void;
	}
	let { form, where = '', tried, onfocus, note, onnote }: Props = $props();

	const rates = (one: Line) =>
		[...new Set([...RATES, Number(one.rate)])].sort((a, b) => a - b).map((bp) => ({ value: String(bp), label: formatPercent(bp) }));

	function remove(index: number) {
		form.lines.splice(index, 1);
		document.getElementById(`${where}line-${Math.max(0, index - 1)}-net`)?.focus();
	}
</script>

{#snippet amount(one: Line, i: number, name: 'net' | 'vat' | 'total')}
	<Control
		id="{where}line-{i}-{name}"
		label={t(name === 'total' ? 'fields.total' : `review.${name}`)}
		bind:value={one[name]}
		numeric
		wrong={tried && (name === 'total' ? form.missing('total') : form.amounts[i][name] === null)}
		onfocus={() => onfocus?.(false)}
		oninput={() => form.typing(one, name)}
		onchange={() => form.left(one, name)}
	/>
{/snippet}

<div class="lines">
	{#each form.lines as one, i (one.key)}
		{const wrong = $derived(form.advice(one))}
		<fieldset>
			<legend class="visually-hidden">{t('review.line', { number: i + 1 })}</legend>
			<div class={['line', { short: form.direction === 'in', whole: !form.printed }]}>
				{@render amount(one, i, 'net')}
				<Control
					id="{where}line-{i}-rate"
					label={t('review.rate')}
					bind:value={one.rate}
					options={rates(one)}
					onfocus={() => onfocus?.(false)}
					onchange={() => form.chooseRate(one)}
				/>
				{@render amount(one, i, 'vat')}
				{#if !form.printed}{@render amount(one, i, 'total')}{/if}
				{#if form.direction === 'out'}
					<Control
						id="{where}line-{i}-deductible"
						label={t('review.deductiblePercent')}
						bind:value={one.deductible}
						numeric
						wrong={tried && form.amounts[i].deductible === null}
						onfocus={() => onfocus?.(true)}
						oninput={() => (one.typed.deductible = true)}
					/>
				{/if}
				{#if form.lines.length > 1}
					<button type="button" class="link remove" aria-label={t('review.removeLine', { number: i + 1 })} onclick={() => remove(i)}>
						<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15" /></svg>
					</button>
				{/if}
			</div>
			{#if wrong}
				<p class="advice" role="status">
					{t(`advice.${wrong.kind}` as Key, { rate: formatPercent(Number(one.rate)), expected: formatAmount(wrong.expected) })}
					<button type="button" class="link" onclick={() => form.follow(one)}>
						{t(wrong.kind === 'split' ? 'advice.useTotal' : 'advice.use', { expected: formatAmount(wrong.expected) })}
					</button>
				</p>
			{/if}
		</fieldset>
	{/each}
	{#if note}
		<p class="source">{#if onnote}<button type="button" class="link" onclick={onnote}>{note}</button>{:else}{note}{/if}</p>
	{/if}
	<div><button type="button" class="link more" onclick={() => form.addLine()}>{t('review.addLine')}</button></div>
</div>

<style>
	fieldset {
		min-width: 0;
		margin: 0;
		padding: 0;
		border: 0;
	}

	.lines {
		display: grid;
		gap: 0.9rem;
	}

	.line {
		--columns: 4;
		display: grid;
		grid-template-columns: repeat(var(--columns), minmax(0, 1fr)) 28px;
		align-items: end;
		gap: 0.8rem 1.2rem;
	}

	.line.whole {
		--columns: 5;
	}

	.line.short {
		--columns: 3;
	}

	.line.short.whole {
		--columns: 4;
	}

	/* A single row uses the whole width. */
	.line:not(:has(.remove)) {
		grid-template-columns: repeat(var(--columns), minmax(0, 1fr));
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

	.advice {
		padding-top: 0.6rem;
		color: var(--out-text);
	}

	.advice .link {
		padding: 0.3rem 0.4rem;
	}

	.source {
		color: var(--text-muted);
		font-size: 0.82rem;
		overflow-wrap: anywhere;
	}

	.source .link {
		padding: 0.15rem 0;
		text-align: left;
	}

	.more {
		font-weight: 700;
	}

	@media (max-width: 959px) {
		.line,
		.line:not(:has(.remove)) {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}

		.remove {
			justify-self: start;
		}
	}
</style>
