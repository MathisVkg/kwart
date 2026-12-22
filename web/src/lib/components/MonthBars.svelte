<script lang="ts">
	import { address } from '#lib/entries.ts';
	import { formatAmount, formatMonth, formatShortMonth, formatWhole } from '#lib/format.ts';
	import { locale, t } from '#lib/i18n/index.ts';
	import type { Figures } from '#lib/overview.ts';

	/** Money in and out for each month of a quarter. Really a table, so a screen reader gets the amounts and not the bars. */
	let { figures }: { figures: Figures } = $props();

	const SIDES = ['in', 'out'] as const;
	/** One scale for both sides. */
	const most = $derived(Math.max(...figures.months.flatMap((one) => [one.in, one.out])));
	const width = (cents: number) => `${Math.max(0.5, (cents / most) * 100).toFixed(2)}%`;
	const whole = (cents: number) => formatWhole(cents, { symbol: false });
	const longest = $derived(Math.max(...figures.months.flatMap((one) => SIDES.map((side) => whole(one[side]).length))));
</script>

<table class={{ long: longest > 7, longer: longest > 10 }}>
	<caption class="visually-hidden">{t('overview.months')}</caption>
	<thead>
		<tr>
			<td></td>
			{#each SIDES as side (side)}<th scope="col" class={side}>{t(`overview.${side}`)}, <span>{formatWhole(figures[side])}</span></th>{/each}
		</tr>
	</thead>
	<tbody>
		{#each figures.months as one (one.month)}
			<tr>
				<th scope="row">{formatShortMonth(one.month, locale)}</th>
				{#each SIDES as side (side)}
					<td>
						<a
							href={address({ period: one.month.slice(0, 7), show: side })}
							aria-label={t(side === 'in' ? 'overview.monthIn' : 'overview.monthOut', { month: formatMonth(one.month, locale), amount: formatAmount(one[side]) })}
						>
							<!-- As wide as an attribute says: the security policy refuses styles inside the page. -->
							{#if one[side] > 0}<svg width={width(one[side])} height="34" aria-hidden="true"><rect class={side} width="100%" height="100%" rx="4" /></svg>{/if}
							<span>{whole(one[side])}</span>
						</a>
					</td>
				{/each}
			</tr>
		{/each}
	</tbody>
</table>

<style>
	table {
		width: 100%;
		table-layout: fixed;
		border-collapse: collapse;
		--label: 3.6rem;
	}

	table.long {
		--label: 5.6rem;
	}

	table.longer {
		--label: 7rem;
	}

	thead td {
		width: 56px;
	}

	th,
	td {
		padding: 0;
		font-weight: 400;
		text-align: left;
	}

	thead th {
		padding-bottom: 0.55rem;
		font-weight: 700;
	}

	thead span {
		white-space: nowrap;
	}

	th.in {
		color: var(--in-text);
	}

	th.out {
		color: var(--out-text);
	}

	/* The same on both sides: the bars share one scale, so their columns must be as wide. */
	th:nth-child(n + 2),
	td:nth-child(n + 2) {
		padding-right: 16px;
	}

	a {
		display: flex;
		align-items: center;
		gap: 8px;
		min-height: 44px;
		padding-right: calc(var(--label) + 8px); /* room for the amount after the longest bar */
		color: inherit;
		text-decoration: none;
	}

	a span {
		margin-right: calc(-1 * var(--label));
		white-space: nowrap;
	}

	a:hover span {
		text-decoration: underline;
		text-underline-offset: 3px;
	}

	a:focus-visible {
		outline-offset: -1px;
	}

	svg {
		flex: none;
	}

	rect.in {
		fill: var(--in);
	}

	rect.out {
		fill: var(--out);
	}

	@media (max-width: 719px) {
		table {
			--label: 3.1rem;
		}

		table.long {
			--label: 4.7rem;
		}

		table.longer {
			--label: 6.4rem;
		}

		thead td {
			width: 42px;
		}

		th:nth-child(n + 2),
		td:nth-child(n + 2) {
			padding-right: 6px;
		}

		svg {
			height: 24px;
		}
	}
</style>
