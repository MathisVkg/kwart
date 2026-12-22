<script lang="ts">
	import { summaryRows, type summary as sum } from '#lib/amounts.ts';
	import type { Direction } from '#lib/documents.ts';
	import { formatAmount } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	/** What an entry comes down to (spec 5.1), for the form and for the page of an entry. */
	interface Props {
		direction: Direction;
		treatment: string;
		summary: ReturnType<typeof sum>;
		/** The page already shows the total. */
		short?: boolean;
	}
	const VAT: string[] = ['charged', 'owed', 'back'];
	let { direction, treatment, summary, short = false }: Props = $props();
</script>

<section aria-label={t('manual.summary')}>
	{#if !short}
		<p class="muted">{t('fields.total')}</p>
		<p class={['total', { long: Math.abs(summary.total) >= 1_000_000 }]}>{formatAmount(summary.total)}</p>
	{/if}
	<dl class={{ short }}>
		{#each summaryRows(direction, treatment, summary) as [key, cents] (key)}<div><dt>{t(`manual.${key}`)}</dt><dd>{formatAmount(cents, { sign: VAT.includes(key) ? 'always' : 'auto' })}</dd></div>{/each}
	</dl>
</section>

<style>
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

	dl.short {
		margin: 0;
		padding: 0.5rem 1.4rem;
		border-radius: 18px;
		background: var(--panel);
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

	@media (max-width: 719px) {
		.total {
			font-size: 3rem;
		}
	}
</style>
