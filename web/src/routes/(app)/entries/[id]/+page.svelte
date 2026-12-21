<script lang="ts">
	import { formatAmount, formatDate, formatPercent } from '#lib/format.ts';
	import { categoryName, t, type Key } from '#lib/i18n/index.ts';

	let { data } = $props();
	const entry = $derived(data.entry);
	const rows = $derived([
		[t('fields.doc_type'), t(`types.${entry.type}`)],
		[t('fields.direction'), t(entry.direction === 'in' ? 'review.moneyIn' : 'review.moneyOut')],
		[t('fields.invoice_number'), entry.invoice_number ?? t('entry.none')],
		[t('fields.invoice_date'), formatDate(entry.invoice_date)],
		[t('fields.due_date'), entry.due_date ? formatDate(entry.due_date) : t('entry.none')],
		[t('fields.category'), categoryName(entry.category)],
		[t('fields.vat_treatment'), t(`treatments.${entry.vat_treatment}` as Key)]
	]);
</script>

<svelte:head><title>{t('app.title', { page: entry.name })}</title></svelte:head>

<div class="page">
	<h1>{entry.name}</h1>
	<p class="total">{formatAmount(entry.total)}</p>
	<p class="muted">{t('entry.saved', { date: formatDate(entry.saved) })}</p>
	<dl>
		{#each rows as [label, value] (label)}<div><dt>{label}</dt><dd>{value}</dd></div>{/each}
	</dl>
	<div class="lines">
		<table>
			<thead>
				<tr><th>{t('review.net')}</th><th>{t('review.rate')}</th><th>{t('review.vat')}</th><th>{t('review.deductible')}</th></tr>
			</thead>
			<tbody>
				{#each entry.lines as line, i (i)}
					<tr>
						<td>{formatAmount(line.net)}</td><td>{formatPercent(line.rate)}</td>
						<td>{formatAmount(line.vat)}</td><td>{formatPercent(line.deductible)}</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
</div>

<style>
	.page {
		max-width: 666px;
	}

	h1 {
		font-size: 1.5rem;
		letter-spacing: -0.02em;
		overflow-wrap: anywhere;
	}

	.total {
		font-size: clamp(2.6rem, 9vw, 5.5rem);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1;
		letter-spacing: -0.04em;
	}

	dl {
		margin: 0;
	}

	dl div {
		display: flex;
		justify-content: space-between;
		gap: 1rem;
		padding-block: 0.7rem;
		border-bottom: 1px solid var(--line);
	}

	dd {
		margin: 0;
		font-weight: 700;
		text-align: right;
		overflow-wrap: anywhere;
	}

	.lines {
		overflow-x: auto;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		font-variant-numeric: tabular-nums;
	}

	th {
		color: var(--text-muted);
		font-weight: 400;
	}

	th,
	td {
		padding: 0.5rem 0.5rem 0.5rem 0;
		text-align: right;
	}

	th:first-child,
	td:first-child {
		text-align: left;
	}
</style>
