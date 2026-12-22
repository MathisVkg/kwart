<script lang="ts">
	import { enhance } from '$app/forms';
	import { page } from '$app/state';
	import PaidDialog from '#lib/components/PaidDialog.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import Summary from '#lib/components/Summary.svelte';
	import { summary } from '#lib/amounts.ts';
	import { countries } from '#lib/documents.ts';
	import { paymentLong } from '#lib/entries.ts';
	import { formatAmount, formatDate, formatPercent } from '#lib/format.ts';
	import { categoryName, t, type Key } from '#lib/i18n/index.ts';
	import { stay } from '#lib/stay.ts';

	let { data, form } = $props();
	const entry = $derived(data.entry);
	const none = t('entry.none');
	const date = (iso: string | null) => (iso ? formatDate(iso) : none);
	const place = $derived(entry.country && countries(entry.country).find((one) => one.value === entry.country)?.label);
	const rows = $derived([
		['direction', t(entry.direction === 'in' ? 'review.moneyIn' : 'review.moneyOut')],
		['doc_type', t(`types.${entry.type}`)],
		['invoice_number', entry.invoice_number ?? none],
		['invoice_date', formatDate(entry.invoice_date)],
		['due_date', date(entry.due_date)],
		['paid_date', date(entry.paid_date)],
		['category', categoryName(entry.category)],
		['vat_treatment', t(`treatments.${entry.vat_treatment}`)],
		['vat_number', entry.vat_number ?? none],
		['country', place || none],
		['note', entry.note ?? none],
		['source', t(`sources.${entry.source}`)],
		['created', formatDate(entry.created)],
		['changed', entry.changed ? formatDate(entry.changed) : t('entry.never')]
	]);
	let paid = $state<PaidDialog>()!;
	let removing = $state<HTMLDialogElement>()!;
</script>

<svelte:head><title>{t('app.title', { page: entry.name })}</title></svelte:head>

<div class="page">
	<p><a href={data.back}>{t(data.fromVat ? 'entry.backVat' : 'entry.back')}</a></p>
	{#if data.changed}<p class="notice" role="status">{t('entry.changesSaved')}</p>{/if}
	<div>
		<h1>{entry.name}</h1>
		<p class="total">{formatAmount(entry.total)}</p>
		<p class={['status', entry.payment.status]}>
			{#if entry.payment.status === 'overdue'}<Icon name="clock" />{:else if entry.payment.status === 'paid'}<Icon name="check" />{/if}{paymentLong(entry.payment)}
		</p>
	</div>
	<Problem text={form?.problem} />
	<div class="actions">
		<a class="button" href={data.edit}>{t('entry.edit')}</a>
		{#if entry.paid_date}
			<form method="POST" action="?/paid" use:enhance={stay}>
				<input type="hidden" name="id" value={entry.id} />
				<button class="button quiet">{t('paid.undo')}</button>
			</form>
		{:else}
			<button type="button" class="button quiet" onclick={() => paid.ask(entry)}>{t('paid.mark')}</button>
		{/if}
		<button type="button" class="button quiet danger" onclick={() => removing.showModal()}>{t('entry.delete')}</button>
	</div>
	<Summary short direction={entry.direction} treatment={entry.vat_treatment} summary={summary(entry.direction, entry.vat_treatment, entry.lines)} />
	<dl>
		{#each rows as [name, value] (name)}<div><dt>{t(`fields.${name}` as Key)}</dt><dd>{value}</dd></div>{/each}
	</dl>
	<h2>{t('fields.vat_lines')}</h2>
	<div class="lines">
		<table>
			<thead>
				<tr>
					<th>{t('review.net')}</th><th>{t('review.rate')}</th><th>{t('review.vat')}</th>
					{#if entry.direction === 'out'}<th>{t('review.deductible')}</th>{/if}
				</tr>
			</thead>
			<tbody>
				{#each entry.lines as line, i (i)}
					<tr>
						<td>{formatAmount(line.net)}</td><td>{formatPercent(line.rate)}</td><td>{formatAmount(line.vat)}</td>
						{#if entry.direction === 'out'}<td>{formatPercent(line.deductible)}</td>{/if}
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
</div>

<PaidDialog bind:this={paid} today={data.today} />

<dialog class="small" bind:this={removing} aria-labelledby="remove-title">
	<h2 id="remove-title">{t('entry.deleteAsk', { name: entry.name, total: formatAmount(entry.total), date: formatDate(entry.invoice_date) })}</h2>
	<p>{t('entry.deleteHelp')}</p>
	<form class="choices" method="POST" action="?/remove" use:enhance>
		<!-- The filters of the list come along in the form: an action has its own address. -->
		<input type="hidden" name="id" value={entry.id} />
		<input type="hidden" name="list" value={page.url.searchParams.toString()} />
		<button class="button quiet danger">{t('entry.deleteYes')}</button>
		<!-- svelte-ignore a11y_autofocus -->
		<button type="button" class="button quiet" autofocus onclick={() => removing.close()}>{t('entry.keep')}</button>
	</form>
</dialog>

<style>
	.page {
		max-width: 666px;
	}

	h1 {
		font-size: 1.5rem;
		letter-spacing: -0.02em;
		overflow-wrap: anywhere;
	}

	h2 {
		margin-top: 0.8rem;
		font-size: 1.06rem;
	}

	dialog h2 {
		margin: 0;
		font-size: 1.3rem;
		overflow-wrap: anywhere;
	}

	.total {
		margin-block: 0.3rem 0.5rem;
		font-size: clamp(2.6rem, 9vw, 5.5rem);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1;
		letter-spacing: -0.04em;
	}

	.status {
		display: flex;
		align-items: center;
		gap: 0.4rem;
		--size: 18px;
	}

	.paid {
		color: var(--text-muted);
	}

	.overdue {
		color: var(--accent-text);
		font-weight: 700;
	}

	.actions {
		display: flex;
		flex-wrap: wrap;
		gap: 0.7rem;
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
		white-space: pre-line;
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
