<script lang="ts">
	import Ring from '#lib/components/Ring.svelte';
	import { t } from '#lib/i18n/index.ts';

	const quarters = [1, 2, 3, 4].map((number) => t('overview.quarter', { number }));

	let { data } = $props();
</script>

<svelte:head><title>{t('app.title', { page: t('overview.title') })}</title></svelte:head>

<h1 class="visually-hidden">{t('overview.title')}</h1>

<div class="overview">
	<div class="ring">
		<Ring band={12} gap={1.3} rest="track" labels={quarters}>
			<p>{t('overview.ring')}</p>
			{#if !data.count}<p class="none">{t('overview.ringEmpty')}</p>{/if}
		</Ring>
	</div>
	<section>
		<p class="muted">{t('overview.kept')}</p>
		{#if data.count}
			<p class="later">{t('overview.later')}</p>
		{:else}
			<h2>{t('overview.empty')}</h2>
			<p class="help muted">{t('overview.emptyHelp')}</p>
		{/if}
		<a class="button" href="/add">{t('overview.add')}</a>
	</section>
</div>

<style>
	.overview {
		display: grid;
		grid-template-columns: 382px 1fr;
		align-items: center;
		gap: 72px;
		padding-inline: 9px;
	}

	p {
		font-size: 1.12rem;
	}

	.none {
		font-size: 1.6rem;
		font-weight: 800;
		font-stretch: 112%;
		letter-spacing: -0.02em;
	}

	section {
		display: grid;
		justify-items: start;
		gap: 0.75rem;
	}

	h2 {
		font-size: clamp(2.4rem, 5.6vw, 4.6rem);
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1;
		letter-spacing: -0.03em;
	}

	.later {
		max-width: 26rem;
		font-size: 1.6rem;
		font-weight: 700;
		line-height: 1.25;
		letter-spacing: -0.02em;
		text-wrap: balance;
	}

	.help {
		font-size: 1rem;
		max-width: 32rem;
		text-wrap: pretty;
	}

	.button {
		margin-top: 0.75rem;
	}

	@media (max-width: 959px) {
		.overview {
			grid-template-columns: 300px 1fr;
			gap: 32px;
		}
	}

	@media (max-width: 719px) {
		.overview {
			grid-template-columns: 1fr;
			gap: 28px;
			padding: 0;
		}

		section {
			order: -1;
		}

		.ring {
			width: 278px;
			margin: 0 auto;
		}
	}
</style>
