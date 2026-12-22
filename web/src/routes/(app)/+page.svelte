<script lang="ts">
	import { enhance } from '$app/forms';
	import { beforeNavigate } from '$app/navigation';
	import Icon from '#lib/components/Icon.svelte';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import Ring from '#lib/components/Ring.svelte';
	import { address, paymentText, signed } from '#lib/entries.ts';
	import { formatAmount, formatDayMonth, formatQuarter, formatWhole, MINUS } from '#lib/format.ts';
	import { categoryName, locale, t } from '#lib/i18n/index.ts';
	import { parsePeriod, periodOf } from '#lib/period.ts';
	import { memory } from '#lib/search.svelte.ts';
	import { signedVat, vatAddress, vatSide, vatWords } from '#lib/vat.ts';

	let { data } = $props();
	const all = $derived(data.overview);
	const { figures } = $derived(all);

	const named = (key: string) => formatQuarter(parsePeriod(key, all.today).start!);
	const numbers = [1, 2, 3, 4].map((number) => t('overview.quarter', { number }));
	/** The current quarter has no address of its own. */
	const to = (key: string) => (key === periodOf(all.today, 'quarter').key ? '/' : `/?quarter=${key}`);
	const links = $derived(
		all.quarters.map(({ key, started, open }) => ({
			name: open ? named(key) : t(started ? 'overview.beforeStart' : 'overview.notStarted', { quarter: named(key) }),
			href: open ? to(key) : null
		}))
	);
	const years = $derived(
		(['previous', 'next'] as const).flatMap((side) => {
			const other = all.years[side];
			return other ? [{ side, ...other, label: t(side === 'previous' ? 'overview.previousYear' : 'overview.nextYear', { quarter: named(other.quarter) }) }] : [];
		})
	);

	const estimate = $derived(signedVat(figures.vat.balance));
	const kept = $derived(formatWhole(figures.kept));
	/** Smaller letters for longer amounts, so they always fit. */
	const size = (text: string, ...steps: number[]) => `size-${steps.filter((step) => text.length > step).length}`;
	/** What is taken off, or added when it is negative. */
	const taken = (cents: number) => `${cents < 0 ? '+' : MINUS}\u00a0${formatAmount(Math.abs(cents))}`;
	const made = $derived([
		t('overview.madeIn', { amount: formatAmount(figures.in) }),
		t('overview.madeOut', { amount: taken(figures.out) }),
		figures.vat_estimate ? t('overview.madeVat', { amount: taken(figures.vat_estimate) }) : t('overview.madeNoVat', { amount: formatAmount(0) })
	]);
	const unpaid = $derived.by(() => {
		const amounts = { receive: formatAmount(figures.to_receive), pay: formatAmount(figures.to_pay) };
		if (figures.to_receive && figures.to_pay) return t('overview.unpaidBoth', amounts);
		return figures.to_receive ? t('overview.unpaidReceive', amounts) : figures.to_pay ? t('overview.unpaidPay', amounts) : null;
	});
	const largest = $derived(figures.categories.filter((one) => one.total > 0).slice(0, 3));
	const vatRows = $derived([
		[t('overview.charged'), figures.vat.charged] as const,
		...(figures.vat.reverse ? [[t('overview.reverse'), figures.vat.reverse] as const] : []),
		[t('overview.deductible'), figures.vat.deductible] as const,
		[t('overview.result', { words: vatWords(figures.vat.balance) }), figures.vat.balance] as const
	]);

	// A link from here opens a list as it says, without an earlier search that still narrows it.
	beforeNavigate(({ to: next }) => {
		if (next?.route.id === '/(app)/entries' && next.url.search) memory.search = '';
	});
</script>

<svelte:head>
	<title>{t('app.title', { page: all.current ? t('overview.title') : t('overview.titleOf', { quarter: named(all.quarter) }) })}</title>
</svelte:head>

<h1 class="visually-hidden">{t('overview.title')}</h1>

{#if all.vat_return || all.documents}
	<section class="reminders" aria-label={t('overview.reminders')}>
		{#if all.vat_return}
			{const { quarter, balance, due } = $derived(all.vat_return)}
			<div class="notice">
				<Icon name="clock" />
				<p>
					{t(balance > 0 ? 'overview.returnCredit' : balance < 0 ? 'overview.return' : 'overview.returnZero', {
						quarter: named(quarter), amount: formatAmount(Math.abs(balance)), date: formatDayMonth(due, locale)
					})}
				</p>
				{#if quarter !== all.quarter}<a href={to(quarter)}>{t('overview.showQuarter', { quarter: named(quarter) })}</a>{/if}
				<form
					method="POST"
					action="?/done"
					use:enhance={() => async ({ update }) => {
						await update({ reset: false, navigate: false, refreshAll: true });
						document.getElementById('content')?.focus({ preventScroll: true }); // the button is gone
					}}
				>
					<input type="hidden" name="quarter" value={quarter} />
					<button class="button quiet" aria-label={t('overview.doneReturn', { quarter: named(quarter) })}>{t('overview.done')}</button>
				</form>
			</div>
		{/if}
		{#if all.documents}
			<div class="notice">
				<Icon name="clock" />
				<p>{all.documents === 1 ? t('overview.document') : t('overview.documents', { count: all.documents })}</p>
				<a href="/add">{t('overview.seeDocuments')}</a>
			</div>
		{/if}
	</section>
{/if}

{#if !all.count}
	<div class="overview first">
		<section class="number">
			<p class="muted">{t('overview.kept')}</p>
			<h2 class="nothing">{t('overview.empty')}</h2>
			<p class="help muted">{t('overview.emptyHelp')}</p>
			<div class="ways">
				<a class="button" href="/add">{t('overview.add')}</a>
				<a class="button quiet" href="/entries/new">{t('overview.byHand')}</a>
			</div>
		</section>
		<div class="ring">
			<Ring band={12} gap={1.3} labels={numbers}>
				<p>{t('overview.vat')}</p>
				<p class="vat size-1">{t('overview.noVat')}</p>
			</Ring>
		</div>
	</div>
{:else}
	<div class="overview">
		<section class="number">
			<h2 class="muted">{all.current ? t('overview.kept') : t('overview.keptIn', { quarter: named(all.quarter) })}</h2>
			<p class={['kept', size(kept, 9, 13), { minus: figures.kept < 0 }]}>{kept}</p>
			<p class="made">
				{#each made as part (part)}<span>{part}</span>{' '}{/each}
				<strong>{t('overview.beforeTax')}</strong>
			</p>
			{#if unpaid}<p class="muted">{unpaid}</p>{/if}
			{#if all.empty}
				<p>
					{t('overview.nothing', { quarter: named(all.quarter) })}
					{#if all.latest}<a href={to(all.latest)}>{t('overview.goToLatest', { quarter: named(all.latest) })}</a>{/if}
				</p>
			{/if}
		</section>

		<nav class="ring" aria-label={t('overview.quarters')}>
			<Ring band={12} gap={1.3} labels={numbers} {links} highlight={all.quarters.findIndex((one) => one.key === all.quarter)} filled={all.days_passed / all.days}>
				<p>{t('overview.vat')}</p>
				<p class={['vat', size(estimate, 12, 14, 17)]}>{estimate}</p>
				<p class={vatSide(figures.vat.balance)}>{vatWords(figures.vat.balance)}</p>
			</Ring>
			{#if years.length}
				<div class="years">
					{#each years as { side, year, quarter, label } (side)}
						<a class={side} href={to(quarter)} aria-label={label} data-sveltekit-reset="false">
							<svg viewBox="0 0 20 20" aria-hidden="true"><path d={side === 'previous' ? 'M12.5 4 6.5 10l6 6' : 'm7.5 4 6 6-6 6'} /></svg>{year}
						</a>
					{/each}
				</div>
			{/if}
		</nav>

		<div class="months"><MonthBars {figures} /></div>
	</div>

	<div class="lists">
		<section>
			<h2>{t('overview.expenses')}</h2>
			{#if largest.length}
				<ul>
					{#each largest as { key, total } (key)}
						<li><a href={address({ period: all.quarter, show: 'out', category: key })}>{categoryName(key)}</a><strong>{formatAmount(total)}</strong></li>
					{/each}
				</ul>
				<a class="all" href={address({ period: all.quarter, show: 'out' })} aria-label={t('overview.seeAllExpenses', { quarter: named(all.quarter) })}>{t('overview.seeAll')}</a>
			{:else}
				<p class="muted">{t('overview.noExpenses')}</p>
			{/if}
		</section>
		<section>
			<h2>{t('overview.open')}</h2>
			{#if all.open.entries.length}
				<ul>
					{#each all.open.entries as one (one.id)}
						<li>
							<span>
								<a href={address({ period: 'all', show: 'unpaid' }, {}, `/entries/${one.id}`)}>{one.name}</a>,
								<span class={{ overdue: one.payment.status === 'overdue' }}>{paymentText(one.payment, all.today, true)}</span>
							</span>
							<strong class={vatSide(signed(one))}>{formatAmount(signed(one), { sign: 'always' })}</strong>
						</li>
					{/each}
				</ul>
				{#if all.open.more}
					<a class="all" href={address({ period: 'all', show: 'unpaid' })} aria-label={t('overview.moreOpen', { count: all.open.more })}>{t('overview.more', { count: all.open.more })}</a>
				{/if}
			{:else}
				<p class="muted">{t('overview.noOpen')}</p>
			{/if}
		</section>
		<section>
			<h2>{t('overview.adds')}</h2>
			<dl>
				{#each vatRows as [name, amount] (name)}<div><dt>{name}</dt><dd class={vatSide(amount)}>{signedVat(amount)}</dd></div>{/each}
			</dl>
			<a class="all" href={vatAddress(all.current ? null : all.quarter)} aria-label={t('overview.detailsOf', { quarter: named(all.quarter) })}>{t('overview.details')}</a>
		</section>
	</div>
{/if}

<style>
	.reminders {
		display: grid;
		gap: 10px;
		margin-bottom: 32px;
	}

	.reminders .notice {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.4rem 1.4rem;
		min-height: 62px;
		--icon: var(--accent-text);
		--size: 20px;
	}

	.reminders p {
		flex: 0 1 auto;
		max-width: calc(100% - 20px - 1.4rem);
	}

	.reminders form {
		margin-left: auto;
	}

	.overview {
		display: grid;
		grid-template: 'ring number' auto 'ring months' auto / 382px minmax(0, 1fr);
		align-items: center;
		gap: 30px 72px;
		padding-inline: 9px 0;
	}

	.overview.first {
		grid-template: 'ring number' / 382px minmax(0, 1fr);
	}

	.number,
	.ring {
		container-type: inline-size;
	}

	.number {
		grid-area: number;
		align-self: end;
		display: grid;
		gap: 0.35rem;
	}

	.first .number {
		align-self: center;
		gap: 0.75rem;
	}

	.number h2.muted,
	.first .number > .muted:first-child {
		font-size: 1.12rem;
		font-weight: 400;
	}

	.months {
		grid-area: months;
		align-self: start;
	}

	.ring {
		grid-area: ring;
	}

	.ring p {
		font-size: 1.12rem;
	}

	.kept {
		font-size: min(5.6rem, 17cqi);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1.05;
		letter-spacing: -0.045em;
		white-space: nowrap;
	}

	.kept.size-1 {
		font-size: min(5.2rem, 12.4cqi);
	}

	.kept.size-2 {
		font-size: min(3.8rem, 8.4cqi);
	}

	.kept.minus {
		color: var(--out-text);
	}

	.made :is(span, strong) {
		white-space: nowrap;
	}

	.made span:last-of-type {
		margin-right: 0.5em;
	}

	.nothing {
		font-size: clamp(2.4rem, 5.6vw, 4.6rem);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1;
		letter-spacing: -0.03em;
	}

	.help {
		max-width: 32rem;
		text-wrap: pretty;
	}

	.ways {
		display: flex;
		flex-wrap: wrap;
		gap: 0.7rem;
		margin-top: 0.75rem;
	}

	.ring .vat {
		font-size: 9cqi;
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1.2;
		letter-spacing: -0.045em;
		white-space: nowrap;
	}

	.ring .vat.size-1 {
		font-size: 7.6cqi;
	}

	.ring .vat.size-2 {
		font-size: 6.4cqi;
	}

	.ring .vat.size-3 {
		font-size: 5cqi;
	}

	.pay {
		color: var(--out-text);
	}

	.favour {
		color: var(--in-text);
	}

	.years {
		display: flex;
		justify-content: space-between;
		margin-top: 8px;
	}

	.years a {
		display: flex;
		align-items: center;
		gap: 4px;
		min-height: 44px;
		padding: 0 14px 0 8px;
		border: 1px solid var(--line-strong);
		border-radius: 10px;
		color: var(--text);
		text-decoration: none;
	}

	.years a:hover {
		background: var(--track);
	}

	.years .next {
		flex-direction: row-reverse;
		margin-left: auto;
		padding: 0 8px 0 14px;
	}

	.years svg {
		width: 20px;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	.lists {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 20px;
		margin-top: 42px;
	}

	.lists section {
		padding: 20px 22px;
		border-radius: 18px;
		background: var(--panel);
	}

	.lists h2 {
		margin-bottom: 0.55rem;
		font-size: 1.15rem;
	}

	ul {
		list-style: none;
	}

	dl {
		margin: 0;
	}

	li,
	dl div {
		display: flex;
		justify-content: space-between;
		gap: 1rem;
		padding-block: 0.6rem;
	}

	li + li,
	dl div + div {
		border-top: 1px solid var(--line);
	}

	li > span {
		min-width: 0;
		overflow-wrap: anywhere;
	}

	li strong,
	dd {
		margin: 0;
		font-weight: 700;
		white-space: nowrap;
	}

	li a {
		color: inherit;
		text-decoration: none;
	}

	li a:hover {
		text-decoration: underline;
		text-underline-offset: 3px;
	}

	.in {
		color: var(--in-text);
	}

	.overdue {
		color: var(--accent-text);
		font-weight: 700;
	}

	.all {
		display: inline-block;
		padding-block: 0.6rem;
	}

	@media (max-width: 959px) {
		.overview,
		.overview.first {
			grid-template-columns: 300px minmax(0, 1fr);
			gap: 24px 32px;
			padding: 0;
		}

		.lists {
			grid-template-columns: minmax(0, 1fr);
		}
	}

	@media (max-width: 719px) {
		.reminders {
			margin-bottom: 24px;
		}

		.overview,
		.overview.first {
			grid-template: 'number' 'ring' 'months' / minmax(0, 1fr);
			gap: 28px;
		}

		.overview.first {
			grid-template-areas: 'number' 'ring';
		}

		.ring {
			width: 278px;
			margin: 0 auto;
		}

		.ring p {
			font-size: 0.95rem;
		}

		.lists {
			margin-top: 28px;
		}
	}
</style>
