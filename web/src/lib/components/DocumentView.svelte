<script lang="ts">
	import { fieldName, type FieldName, type ReadLine, type Review } from '#lib/documents.ts';
	import { formatAmount, formatDate, formatPercent } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	/** The pages as images, or a summary of a Peppol file. `mark` is the field whose words are highlighted. */
	let { review, mark }: { review: Review; mark: FieldName | null } = $props();

	const place = $derived(mark && review.places[mark]);
	const amount = (cents: number) => formatAmount(cents, { symbol: false });
	const value = (name: FieldName) => review.fields[name].value;
	const facts = $derived(
		review.summary
			? [
					[t('document.supplier'), review.summary.supplier],
					[t('document.customer'), review.summary.customer],
					[fieldName('invoice_number'), value('invoice_number')],
					[fieldName('invoice_date'), value('invoice_date') && formatDate(value('invoice_date'))],
					[fieldName('due_date'), value('due_date') && formatDate(value('due_date'))],
					...((value('vat_lines') ?? []) as ReadLine[]).map(([net, rate, vat]) => [
						t('document.vatLine', { rate: formatPercent(rate) }),
						t('document.vatOf', { net: amount(net), vat: amount(vat) })
					]),
					[fieldName('total'), value('total') !== null && `${amount(value('total'))} ${value('currency') ?? ''}`]
				].filter(([, text]) => text)
			: []
	);
	const numbers = $derived(Array.from({ length: review.pages }, (_, i) => i + 1));
</script>

<div class="document">
	{#if review.summary}
		<section>
			<h2>{t('document.peppol')}</h2>
			<dl>
				{#each facts as [label, text], i (i)}<div><dt>{label}</dt><dd>{text}</dd></div>{/each}
			</dl>
			{#if review.summary.items.length}
				<h3>{t('document.lines')}</h3>
				<dl>
					{#each review.summary.items as item, i (i)}
						<div><dt>{item.name}</dt><dd>{item.net === null ? '' : amount(item.net)}</dd></div>
					{/each}
				</dl>
			{/if}
		</section>
	{:else if review.pages}
		<!-- It scrolls, so the keyboard must be able to reach it. -->
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<div class="pages" role="group" aria-label={review.name} tabindex="0">
			{#each numbers as number (number)}
				<div class="sheet">
					<img src="/add/{review.id}/page/{number}" alt={t('document.page', { number, count: review.pages })} loading={number === 1 ? 'eager' : 'lazy'} />
					{#if place?.[0] === number}
						<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">
							<rect x={place[1] - 8} y={place[2] - 5} width={place[3] + 16} height={place[4] + 10} />
						</svg>
					{/if}
				</div>
			{/each}
		</div>
	{:else}
		<section><p>{t(review.available ? 'document.noImage' : 'document.gone')}</p></section>
	{/if}
	<p class="muted">{review.name}. {t('document.reminder')}</p>
</div>

<style>
	.document {
		display: grid;
		gap: 0.9rem;
		overflow-wrap: anywhere;
	}

	section {
		display: grid;
		gap: 1rem;
		padding: 1.6rem;
		border-radius: 8px;
		background: var(--panel);
	}

	h3,
	dl {
		margin: 0;
	}

	h3 {
		font-size: 1rem;
	}

	dl div {
		display: flex;
		justify-content: space-between;
		gap: 1rem;
		padding-block: 0.5rem;
		border-bottom: 1px solid var(--line);
	}

	dt {
		color: var(--text-muted);
	}

	dd {
		margin: 0;
		font-weight: 700;
		text-align: right;
	}

	.pages {
		display: grid;
		gap: 12px;
		max-height: calc(100dvh - 150px);
		overflow-y: auto;
		border: 1px solid var(--line);
		border-radius: 6px;
	}

	.sheet {
		position: relative;
	}

	img {
		display: block;
		width: 100%;
		min-height: 200px;
	}

	svg {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
	}

	/* The words stay readable through it, on paper that is white in both themes. */
	rect {
		fill: var(--ask);
		fill-opacity: 0.45;
	}
</style>
