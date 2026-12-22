<script lang="ts">
	import { enhance } from '$app/forms';
	import { afterNavigate, goto } from '$app/navigation';
	import { page } from '$app/state';
	import Empty from '#lib/components/Empty.svelte';
	import { address, near } from '#lib/entries.ts';
	import { formatAmount, formatPercent, formatQuarter } from '#lib/format.ts';
	import { categoryName, t, type Key } from '#lib/i18n/index.ts';
	import { parsePeriod } from '#lib/period.ts';
	import { openSections, SECTIONS, signedVat, vatAddress, vatSide, vatWords, type Section, type VatRow } from '#lib/vat.ts';

	let { data } = $props();
	const vat = $derived(data.vat);
	const named = (key: string) => formatQuarter(parsePeriod(key, '').start!);
	const steps = $derived([
		{ to: vat.previous, label: 'vat.previous' as const, path: 'M12.5 4 6.5 10l6 6' },
		{ to: vat.next, label: 'vat.next' as const, path: 'm7.5 4 6 6-6 6' }
	]);

	// Which sections are open stands in the address, so coming back finds them as they were.
	const inAddress = () => openSections(page.url.searchParams.get('open'));
	let open = $state(inAddress());
	afterNavigate(({ type }) => {
		if (type !== 'goto') open = inAddress(); // a click here is ahead of the address
	});
	const wanted = $derived(page.url.searchParams.get('quarter') && vat.quarter);
	function toggle(one: Section) {
		open = SECTIONS.filter((other) => (other === one) !== open.includes(other));
		goto(vatAddress(wanted, open), { replace: true, reset: false });
	}

	const sum = $derived([
		{ text: t('vat.sumCharged', { amount: signedVat(vat.vat.charged) }), cents: vat.vat.charged },
		{ text: t('vat.sumReverse', { amount: signedVat(vat.vat.reverse) }), cents: vat.vat.reverse },
		{ text: t('vat.sumDeductible', { amount: signedVat(vat.vat.deductible) }), cents: vat.vat.deductible }
	]);
	/** Every row opens its entry, which leads back to that row. */
	const entry = (id: number, row = '') => address({ vat: vat.quarter, open: open.join('.'), row }, {}, `/entries/${id}`);
	const treatment = (key: string) => t(`treatments.${key}` as Key);
	const day = (iso: string) => near(iso, iso);
	const plain = (cents: number) => formatAmount(cents, { symbol: false });
	const signed = (cents: number) => formatAmount(cents, { symbol: false, sign: 'always' });
	const help = (one: Section) => t(one === 'deductible' && vat.vat.reverse ? 'vat.help.deductibleReverse' : `vat.help.${one}`);
	const without = (one: Section, count: number) => t(`vat.without.${one}${count === 1 ? 'One' : ''}` as Key, { count });

	const heads: Record<Section, { name: Key; number?: true }[]> = {
		charged: [{ name: 'fields.vat_treatment' }, { name: 'review.net', number: true }, { name: 'review.rate', number: true }, { name: 'review.vat', number: true }],
		reverse: [{ name: 'review.net', number: true }, { name: 'review.rate', number: true }, { name: 'vat.due', number: true }],
		deductible: [{ name: 'fields.category' }, { name: 'review.vat', number: true }, { name: 'vat.part', number: true }, { name: 'vat.deducted', number: true }]
	};
	/** What stands between the name and the last amount. */
	const cells = (one: Section, row: VatRow) =>
		one === 'charged' ? [treatment(row.treatment), plain(row.net), formatPercent(row.rate)]
		: one === 'reverse' ? [plain(row.net), formatPercent(row.rate)]
		: [categoryName(row.category), plain(row.vat!), formatPercent(row.deductible!)];
	/** The same on a phone, in one line. */
	const short = (one: Section, row: VatRow) =>
		[
			day(row.date),
			one === 'charged' ? treatment(row.treatment) : one === 'deductible' && categoryName(row.category),
			one === 'deductible'
				? t('vat.onNet', { rate: formatPercent(row.deductible!), net: formatAmount(row.vat!) })
				: t('vat.onNet', { rate: formatPercent(row.rate), net: formatAmount(row.net) })
		].filter(Boolean).join(', ');
</script>

<svelte:head><title>{t('app.title', { page: t('vat.titleOf', { quarter: named(vat.quarter) }) })}</title></svelte:head>

<div class="page">
	<div class="head">
		<h1>{t('vat.titleOf', { quarter: named(vat.quarter) })}</h1>
		<nav aria-label={t('vat.quarters')}>
			{#each steps as { to, label, path } (label)}
				{#if to}
					<a class="step" href={vatAddress(to, open)} aria-label={t(label, { quarter: named(to) })} data-sveltekit-reset="false">
						<svg viewBox="0 0 20 20" aria-hidden="true"><path d={path} /></svg>
					</a>
				{/if}
			{/each}
		</nav>
	</div>
	<p class="muted">{t('vat.official')}</p>

	{#if !vat.count}
		<Empty title={t('vat.empty')} help={t('vat.emptyHelp')} add={t('vat.add')} />
	{:else}
		<section class="result" aria-label={t('overview.vat')}>
			<p class="muted">{t('overview.vat')}</p>
			<p class="amount"><strong class={vatSide(vat.vat.balance)}>{signedVat(vat.vat.balance)}</strong> <span class={vatSide(vat.vat.balance)}>{vatWords(vat.vat.balance)}</span></p>
			<p class="sum">{#each sum as { text, cents } (text)}<span class={vatSide(cents)}>{text}</span>{' '}{/each}</p>
			{#if vat.empty}
				<p>
					{t('vat.nothing', { quarter: named(vat.quarter) })}
					{#if vat.latest && vat.latest !== vat.quarter}<a href={vatAddress(vat.latest)}>{t('vat.goToLatest', { quarter: named(vat.latest) })}</a>{/if}
				</p>
			{/if}
		</section>

		{#if vat.hints.length}
			<section class="checks" aria-labelledby="checks">
				<h2 id="checks">{t('vat.checks')}</h2>
				<p class="muted">{t('vat.checksHelp')}</p>
				<ul>
					{#each vat.hints as one (`${one.entry} ${one.hint}`)}
						<li>
							<p>
								<a href={entry(one.entry, 'checks')}>{one.name}</a>, {day(one.date)}.
								{t(`vat.hints.${one.hint}`, { category: categoryName(one.category), default: formatPercent(one.default), treatment: treatment(one.treatment) })}
							</p>
							<form
								method="POST"
								action="?/right"
								use:enhance={() => async ({ update }) => {
									await update({ reset: false, navigate: false, refreshAll: true });
									document.getElementById('content')?.focus({ preventScroll: true }); // the button is gone
								}}
							>
								<input type="hidden" name="entry" value={one.entry} />
								<input type="hidden" name="hint" value={one.hint} />
								<button class="button quiet" aria-label={t('vat.rightOne', { name: one.name, date: day(one.date) })}>{t('vat.right')}</button>
							</form>
						</li>
					{/each}
				</ul>
			</section>
		{/if}

		<div class="sections">
			{#each SECTIONS as one (one)}
				{const { rows, without: count } = $derived(vat.sections[one])}
				{const shown = $derived(open.includes(one))}
				<section>
					<h2>
						<button type="button" aria-expanded={shown} aria-controls="{one}-rows" onclick={() => toggle(one)}>
							<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m7.5 4 6 6-6 6" /></svg>
							<span>{t(`vat.sections.${one}`)}</span>
							<strong class={vatSide(vat.vat[one])}>{signedVat(vat.vat[one])}</strong>
						</button>
					</h2>
					<div id="{one}-rows" class="inside" hidden={!shown}>
						{#if shown}
							<p class="muted">{help(one)}</p>
							{#if rows.length}
								<table class={one}>
									<thead>
										<tr>
											<th>{t('vat.date')}</th><th>{t('fields.party_name')}</th>
											{#each heads[one] as { name, number } (name)}<th class={{ number }}>{t(name)}</th>{/each}
										</tr>
									</thead>
									<tbody>
										{#each rows as row, i (i)}
											{const id = $derived(`${one}-${row.entry}`)}
											<tr id={rows[i - 1]?.entry === row.entry ? undefined : id}>
												<td class="wide">{day(row.date)}</td>
												<td class="name"><a href={entry(row.entry, id)}>{row.name}</a></td>
												{#each cells(one, row) as text, j (j)}<td class={['wide', { number: heads[one][j].number }]}>{text}</td>{/each}
												<td class={['number', 'last', vatSide(row.effect)]}>{signed(row.effect)}</td>
												<td class="short">{short(one, row)}</td>
											</tr>
										{/each}
									</tbody>
								</table>
							{:else}
								<p>{t('vat.noRows', { quarter: named(vat.quarter) })}</p>
							{/if}
							{#if count}
								<p>{without(one, count)} <a href={address({ period: vat.quarter, no_vat: one })}>{t(count === 1 ? 'vat.seeOne' : 'vat.see')}</a></p>
							{/if}
						{/if}
					</div>
				</section>
			{/each}
		</div>
	{/if}
</div>

<style>
	.head,
	nav {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 10px;
	}

	.head {
		gap: 0.8rem 1.6rem;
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

	.step:hover {
		background: var(--track);
	}

	svg {
		width: 20px;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	.result {
		container-type: inline-size;
		display: grid;
		gap: 0.35rem;
		padding-block: 0.6rem 0.8rem;
	}

	.amount {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 0 1rem;
		font-size: 1.3rem;
		font-weight: 700;
	}

	.amount strong {
		font-size: min(4.6rem, 10.5cqi);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1.1;
		letter-spacing: -0.045em;
		white-space: nowrap;
	}

	.sum span {
		margin-right: 0.5em;
		white-space: nowrap;
	}

	.pay {
		color: var(--out-text);
	}

	.favour {
		color: var(--in-text);
	}

	.checks {
		padding: 1.1rem 1.3rem 0.4rem;
		border-radius: 14px;
		background: var(--panel);
	}

	ul {
		margin-top: 0.5rem;
		list-style: none;
	}

	li {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem 1.4rem;
		padding-block: 0.7rem;
		border-top: 1px solid var(--line);
	}

	li p {
		flex: 1 1 20rem;
		min-width: 0;
		overflow-wrap: anywhere;
	}

	li a {
		color: var(--text);
		font-weight: 700;
	}

	.sections {
		border-top: 1px solid var(--line);
	}

	.sections section {
		border-bottom: 1px solid var(--line);
	}

	h2 button {
		display: flex;
		align-items: center;
		gap: 0.7rem;
		width: 100%;
		min-height: 66px;
		padding: 0.6rem 16px;
		border: 0;
		background: none;
		text-align: left;
		cursor: pointer;
	}

	h2 button:hover {
		background: var(--panel);
	}

	h2 button:focus-visible {
		outline-offset: -3px;
	}

	h2 svg {
		flex: none;
	}

	[aria-expanded='true'] svg {
		transform: rotate(90deg);
	}

	h2 strong {
		margin-left: auto;
		white-space: nowrap;
	}

	.inside:not([hidden]) {
		display: grid;
		gap: 0.7rem;
		padding-bottom: 1.4rem;
	}

	.inside > p {
		max-width: 60rem;
		padding-inline: 16px;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		table-layout: fixed;
		font-variant-numeric: tabular-nums;
	}

	th {
		color: var(--text-muted);
		font-weight: 400;
		text-align: left;
	}

	th:first-child {
		width: 10%;
	}

	th:nth-child(2) {
		width: 30%;
	}

	th,
	td {
		height: 46px;
		padding: 0.3rem 1rem 0.3rem 0;
		border-top: 1px solid var(--line);
		overflow-wrap: anywhere;
	}

	:is(th, td):first-child {
		padding-left: 16px;
	}

	.number {
		text-align: right;
		white-space: nowrap;
	}

	th.number {
		white-space: normal;
	}

	:is(th:last-child, .last) {
		padding-right: 16px;
	}

	.last {
		font-weight: 700;
	}

	.short {
		display: none;
	}

	/* Coming back to a row shows it in the middle, not below the header. */
	tr[id] {
		scroll-margin-block: 40vh;
	}

	#checks {
		scroll-margin-top: calc(var(--header) + 20px);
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

	@media (max-width: 719px) {
		h2 button {
			padding-inline: 0;
		}

		h2 {
			font-size: 1.12rem;
		}

		.inside > p {
			padding-inline: 0;
		}

		table,
		tbody {
			display: block;
		}

		thead,
		.wide {
			display: none;
		}

		tr {
			display: grid;
			grid-template-columns: minmax(0, 1fr) auto;
			column-gap: 1rem;
			padding: 0.7rem 0;
			border-top: 1px solid var(--line);
		}

		td,
		td.last {
			height: auto;
			padding: 0;
			border: 0;
		}

		.short {
			display: block;
			grid-column: 1 / -1;
			color: var(--text-muted);
			font-size: 0.95rem;
		}
	}
</style>
