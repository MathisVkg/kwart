<script lang="ts">
	import { enhance } from '$app/forms';
	import { afterNavigate, goto } from '$app/navigation';
	import Empty from '#lib/components/Empty.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import PaidDialog from '#lib/components/PaidDialog.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import RestoreAsk from '#lib/components/RestoreAsk.svelte';
	import { address, kind, near, paymentText, SHOWS, signed, type Choice, type List } from '#lib/entries.ts';
	import { formatAmount, formatDate, formatMonth, formatQuarter } from '#lib/format.ts';
	import { categoryName, locale, t } from '#lib/i18n/index.ts';
	import { beside, periodOf, resize, UNITS, type Period } from '#lib/period.ts';
	import { memory } from '#lib/search.svelte.ts';
	import { stay } from '#lib/stay.ts';

	let { data, form } = $props();
	const period = $derived(data.period);
	const choice = $derived<Choice>({ period: period.key, show: data.show, category: data.category, no_vat: data.no_vat });

	const title = ({ unit, key, start }: Period) =>
		unit === 'all' ? t('entries.all') : unit === 'year' ? key : unit === 'quarter' ? formatQuarter(start!) : formatMonth(start!, locale);
	const steps = $derived([
		{ to: beside(period, -1), label: 'entries.previous' as const, path: 'M12.5 4 6.5 10l6 6' },
		{ to: beside(period, 1), label: 'entries.next' as const, path: 'm7.5 4 6 6-6 6' }
	]);

	// --- Searching, a moment after the last letter. The text goes in the body, never in an address.
	let found = $state.raw<{ search: string; list: List } | null>(null);
	let failed = $state(false);
	const search = $derived(memory.search.trim());
	$effect(() => {
		const query = search;
		const where = address(choice, {}, '/entries/search');
		void data.list; // again after a change
		if (!query) {
			found = null;
			failed = false;
			return;
		}
		const stop = new AbortController();
		const timer = setTimeout(async () => {
			try {
				const answer = await fetch(where, {
					method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ search: query }), signal: stop.signal
				});
				if (answer.redirected) return location.reload(); // signed out meanwhile
				if (!answer.ok) throw new Error();
				found = { search: query, list: await answer.json() };
				failed = false;
			} catch {
				if (!stop.signal.aborted) failed = true;
			}
		}, 180);
		return () => {
			clearTimeout(timer);
			stop.abort();
		};
	});
	const list = $derived(search && found ? found.list : data.list);
	const narrowed = $derived(!!search || data.show !== 'all' || !!data.category || !!data.no_vat);

	// --- An entry that was just saved or restored
	const fresh = $derived(data.saved ?? data.restored);
	afterNavigate(() => {
		if (!fresh) return;
		memory.search = '';
		const row = document.getElementById(`entry-${fresh}`);
		row?.scrollIntoView({ block: 'center' });
		row?.querySelector('a')?.focus({ preventScroll: true });
	});

	let closed = $state.raw<unknown>(null);
	const asked = $derived(form && 'duplicate' in form && form.duplicate && closed !== form ? form : null);
	const back = (id: number) => document.querySelector<HTMLElement>(`#entry-${id} a`)?.focus();
	let paid = $state<PaidDialog>()!;
</script>

<svelte:head><title>{t('app.title', { page: t('entries.title') })}</title></svelte:head>

<div class="page">
	{#if data.saved}<p class="notice" role="status">{t('entries.saved')}</p>{/if}
	{#if data.restored}<p class="notice" role="status">{t('entries.restored')}</p>{/if}
	{#if asked?.duplicate}
		<RestoreAsk id={asked.restoring} duplicate={asked.duplicate} onclose={() => (closed = form)} />
	{:else if data.deleted}
		<div class="notice undo" role="status">
			<span>{t('entries.deletedOne', { name: data.deleted.name })}</span>
			<form method="POST" action="?/restore" use:enhance={stay}>
				<input type="hidden" name="id" value={data.deleted.id} />
				<button class="link">{t('entries.undo')}</button>
			</form>
		</div>
	{/if}

	<div class="head">
		<div class="period">
			<h1>{title(period)}</h1>
			<nav aria-label={t('entries.period')}>
				{#if period.unit !== 'all'}
					{#each steps as { to, label, path } (label)}
						{#if to}
							<a class="step" href={address({ ...choice, period: to.key })} aria-label={t(label, { period: title(to) })} data-sveltekit-reset="false">
								<svg viewBox="0 0 20 20" aria-hidden="true"><path d={path} /></svg>
							</a>
						{/if}
					{/each}
				{/if}
				<div class="units">
					{#each UNITS as unit (unit)}
						<a
							href={address({ ...choice, period: resize(period, unit, data.today).key })}
							aria-current={period.unit === unit ? 'true' : undefined}
							data-sveltekit-reset="false">{t(`entries.units.${unit}`)}</a
						>
					{/each}
				</div>
			</nav>
		</div>
		<dl class="totals" aria-live="polite">
			<div><dt>{t('entries.in')}</dt><dd class="in">{formatAmount(list.in)}</dd></div>
			<div><dt>{t('entries.out')}</dt><dd class="out">{formatAmount(list.out)}</dd></div>
		</dl>
	</div>

	{#if !list.count}
		<Empty title={t('entries.empty')} help={t('entries.emptyHelp')} add={t('entries.add')}>
			<a href="/entries/new">{t('entries.byHandInstead')}</a>
		</Empty>
	{:else}
		<div class="tools">
			<nav class="pills" aria-label={t('entries.filter')}>
				{#each SHOWS as show (show)}
					<a href={address({ ...choice, show })} aria-current={data.show === show ? 'true' : undefined} data-sveltekit-reset="false"
						>{t(`entries.shows.${show}`)}</a
					>
				{/each}
			</nav>
			<label class="visually-hidden" for="category">{t('fields.category')}</label>
			<select
				id="category"
				value={data.category ?? ''}
				onchange={({ currentTarget }) => goto(address({ ...choice, category: currentTarget.value }), { reset: false })}
			>
				<option value="">{t('entries.anyCategory')}</option>
				{#each list.categories as key (key)}<option value={key}>{categoryName(key)}</option>{/each}
			</select>
			<div class="search">
				<label for="search">{t('entries.search')}</label>
				<input id="search" type="search" bind:value={memory.search} placeholder={t('entries.searchExample')} maxlength="200" autocomplete="off" />
			</div>
			<a class="button by-hand" href={address(choice, {}, '/entries/new')}>{t('entries.byHand')}</a>
		</div>
		{#if data.no_vat}
			<p class="notice only">{t(`entries.noVat.${data.no_vat}`)} <a href={address({ ...choice, no_vat: null })} data-sveltekit-reset="false">{t('entries.noVatOff')}</a></p>
		{/if}
		{#if failed}<Problem text={t('entries.searchFailed')} />{/if}

		{#if list.entries.length}
			<table>
				<thead>
					<tr>
						<th>{t('entries.date')}</th><th>{t('fields.party_name')}</th><th>{t('fields.category')}</th><th>{t('entries.payment')}</th>
						<th class="number">{t('review.vat')}</th><th class="number">{t('fields.total')}</th>
						<th class="bin"><span class="visually-hidden">{t('entry.delete')}</span></th>
					</tr>
				</thead>
				<tbody>
					{#each list.entries as row (row.id)}
						{const day = $derived(near(row.date, period.unit === 'all' ? '1900-01-01' : row.date))}
						<tr id="entry-{row.id}" class={{ fresh: row.id === fresh }}>
							<td class="date">{day}</td>
							<td class="name"><a href={address(choice, {}, `/entries/${row.id}`)}>{row.name}</a></td>
							<td class="category">{kind(row)}</td>
							<td class="payment">
								<span class="day">{day},</span>
								{#if row.type === 'credit_note'}<span class="day">{t('entries.credit')},</span>{/if}
								<span class={['long state', row.payment.status]}>{@render mark(row.payment.status)}{paymentText(row.payment, row.date)}</span>
								<span class={['short state', row.payment.status]}>{@render mark(row.payment.status)}{paymentText(row.payment, row.date, true)}</span>
								{#if row.payment.status !== 'paid'}
									<button type="button" class="link" aria-label={t('paid.markOne', { name: row.name })} onclick={() => paid.ask(row)}>{t('paid.mark')}</button>
								{/if}
							</td>
							<td class="vat number">{formatAmount(row.vat, { symbol: false })}</td>
							<td class={['sum', 'number', signed(row) > 0 ? 'in' : signed(row) < 0 && 'out']}>{formatAmount(signed(row), { symbol: false, sign: 'always' })}</td>
							<td class="bin">
								<form method="POST" action="?/remove" use:enhance>
									<input type="hidden" name="id" value={row.id} />
									<input type="hidden" name="list" value={address(choice).split('?')[1] ?? ''} />
									<button aria-label={t('entries.deleteOne', { name: row.name, total: formatAmount(row.total), date: formatDate(row.date) })}><Icon name="bin" /></button>
								</form>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		{:else if !list.in_period && list.latest}
			{const latest = $derived(periodOf(list.latest, period.unit))}
			<section class="nothing">
				<h2>{t('entries.nothingThen')}</h2>
				<a href={address({ ...choice, period: latest.key })}>{t('entries.goToLatest', { period: title(latest) })}</a>
			</section>
		{:else}
			<section class="nothing">
				<h2>{t(search ? 'entries.notFound' : 'entries.noneLikeThat')}</h2>
				{#if narrowed}
					<a href={address({ period: period.key })} onclick={() => (memory.search = '')}>{t('entries.showAll')}</a>
				{/if}
			</section>
		{/if}
	{/if}
	<p class="gone"><a href={address(choice, {}, '/entries/deleted')}>{t('deleted.title')}</a></p>
</div>

{#snippet mark(status: string)}
	{#if status === 'overdue'}<Icon name="clock" />{:else if status === 'paid'}<Icon name="check" />{/if}
{/snippet}

<PaidDialog bind:this={paid} today={data.today} onpaid={back} />

<style>
	.head,
	.period,
	.period nav,
	.units,
	.totals,
	.tools,
	.pills,
	.search {
		display: flex;
		align-items: center;
		gap: 10px;
	}

	.head {
		flex-wrap: wrap;
		justify-content: space-between;
		gap: 1rem 2rem;
	}

	.period {
		flex-wrap: wrap;
		gap: 0.8rem 1.6rem;
	}

	h1 {
		white-space: nowrap;
	}

	.step {
		display: grid;
		place-items: center;
		width: 44px;
		height: 44px;
		border: 1px solid var(--line-strong);
		border-radius: 10px;
		color: var(--text);
	}

	.step svg {
		width: 20px;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	:is(.step, .pills a, .units a):hover {
		background: var(--track);
		color: var(--text);
	}

	.units {
		gap: 2px;
		padding: 4px;
		border-radius: 12px;
		background: var(--panel);
	}

	.units a {
		padding: 0.45rem 0.8rem;
		border-radius: 9px;
		color: var(--text-muted);
		text-decoration: none;
	}

	.units a[aria-current] {
		background: var(--track);
		color: var(--text);
		font-weight: 700;
	}

	.totals {
		flex-wrap: wrap;
		gap: 0.3rem 2.2rem;
		margin: 0;
	}

	.totals div {
		display: flex;
		align-items: baseline;
		gap: 0.3rem;
	}

	dd {
		margin: 0;
		font-size: 1.5rem;
		font-weight: 700;
		white-space: nowrap;
	}

	.in {
		color: var(--in-text);
	}

	.out {
		color: var(--out-text);
	}

	/* An icon and words, on one line with the text. */
	.state {
		--size: 16px;
	}

	.state :global(svg) {
		margin-right: 0.3rem;
		vertical-align: -0.15em;
	}

	.state.paid {
		color: var(--text-muted);
	}

	.state.overdue {
		color: var(--accent-text);
		font-weight: 700;
	}

	.tools {
		flex-wrap: wrap;
	}

	.pills a,
	select,
	.search input {
		min-height: 44px;
		border: 1px solid var(--line-strong);
		border-radius: 10px;
	}

	.pills a {
		display: grid;
		place-items: center;
		padding: 0 1rem;
		color: var(--text);
		font-weight: 700;
		text-decoration: none;
		white-space: nowrap;
	}

	.pills a[aria-current] {
		background: var(--track);
	}

	select {
		max-width: 15rem;
		padding: 0 0.7rem;
		background: var(--bg);
	}

	.search {
		margin-left: auto;
	}

	.search label {
		color: var(--text-muted);
	}

	.search input {
		width: 260px;
		min-width: 0;
		padding: 0 0.9rem;
		background: none;
	}

	.search input::placeholder {
		color: var(--text-muted);
		opacity: 1;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		table-layout: fixed;
		font-variant-numeric: tabular-nums;
	}

	th {
		width: 11%;
		color: var(--text-muted);
		font-weight: 400;
		text-align: left;
	}

	th:nth-child(1) {
		width: 9%;
	}

	th:nth-child(2) {
		width: 23%;
	}

	th:nth-child(3) {
		width: 23%;
	}

	th:nth-child(4) {
		width: 21%;
	}

	th,
	td {
		height: 46px;
		padding: 0.3rem 1rem 0.3rem 0;
		border-bottom: 1px solid var(--line);
		overflow-wrap: anywhere;
	}

	/* Room inside the row, so its background doesn't touch the text. The rows themselves are as wide as the page. */
	:is(th, td):first-child {
		padding-left: 16px;
	}

	.bin {
		width: 76px;
		padding: 0 16px 0 16px;
		text-align: right;
	}

	/* Above the link of the row, and on the other side from "Mark as paid". */
	.bin button {
		position: relative;
		z-index: 1;
		display: grid;
		place-items: center;
		width: 44px;
		height: 44px;
		padding: 0;
		border: 0;
		border-radius: 10px;
		background: none;
		color: var(--text-muted);
		cursor: pointer;
	}

	.bin button:hover {
		background: var(--track);
		color: var(--out-text);
	}

	.bin button:focus-visible {
		outline-offset: -3px;
		border-radius: 10px;
	}

	.number {
		padding-right: 0;
		text-align: right;
		white-space: nowrap;
	}

	tbody tr {
		position: relative;
	}

	tbody tr:hover {
		background: var(--panel);
	}

	.name a {
		color: var(--text);
		font-weight: 700;
		text-decoration: none;
	}

	/* The whole row opens the entry. */
	.name a::after {
		content: '';
		position: absolute;
		inset: 0;
	}

	.payment .long {
		margin-right: 0.6rem;
	}

	.payment .link {
		position: relative;
		z-index: 1;
		padding-block: 0.45rem;
		white-space: nowrap;
	}

	.sum {
		font-weight: 700;
	}

	.day,
	.short {
		display: none;
	}

	.fresh {
		animation: fresh 3.5s ease-out;
	}

	@keyframes fresh {
		0%,
		50% {
			background: var(--track);
		}
	}

	.undo {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0 1rem;
		padding-block: 0.3rem;
		overflow-wrap: anywhere;
	}

	.only {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 1rem;
	}

	.nothing {
		display: grid;
		gap: 0.6rem;
		padding-block: 2.5rem;
	}

	.gone {
		padding-top: 1rem;
	}

	@media (max-width: 1099px) {
		.search {
			margin-left: 0;
		}
	}

	@media (max-width: 719px) {
		.tools > :is(.search, select) {
			flex: 1 1 100%;
			min-width: 0;
			max-width: none;
		}

		.search input {
			flex: 1;
		}

		.pills {
			flex-wrap: wrap;
			gap: 8px;
		}

		.pills a {
			padding-inline: 0.8rem;
		}

		.by-hand {
			width: 100%;
		}

		.period nav {
			flex-wrap: wrap;
		}

		.units a {
			padding-inline: 0.6rem;
		}

		.totals {
			gap: 1.8rem;
		}

		.totals div {
			display: block;
		}

		dd {
			font-size: 1.4rem;
		}

		table,
		tbody {
			display: block;
		}

		/* On a phone, deleting stays on the page of the entry. */
		thead,
		.date,
		.category,
		.vat,
		.bin,
		.long {
			display: none;
		}

		.short,
		.day {
			display: inline;
		}

		tr {
			display: grid;
			grid-template-columns: minmax(0, 1fr) auto;
			column-gap: 1rem;
			padding: 0.7rem 16px;
			border-bottom: 1px solid var(--line);
		}

		td,
		td:first-child {
			height: auto;
			padding: 0;
			border: 0;
		}

		.payment {
			grid-row: 2;
			grid-column: 1 / -1;
			color: var(--text-muted);
			font-size: 0.95rem;
		}

		.payment .link {
			float: right;
			padding-block: 0;
		}
	}
</style>
