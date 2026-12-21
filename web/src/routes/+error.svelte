<script lang="ts">
	import { page } from '$app/state';
	import Logo from '#lib/components/Logo.svelte';
	import { t } from '#lib/i18n/index.ts';

	const message = $derived(
		page.status === 404 ? t('errors.notFound') : page.status === 503 ? t('errors.unavailable') : t('errors.other')
	);
</script>

<svelte:head><title>{t('app.title', { page: t('errors.title') })}</title></svelte:head>

<main>
	<Logo />
	<h1>{t('errors.title')}</h1>
	<p class="muted">{message}</p>
	<a class="button" href="/">{t('errors.back')}</a>
</main>

<style>
	main {
		display: grid;
		justify-items: start;
		align-content: center;
		gap: 1.25rem;
		min-height: 100dvh;
		max-width: 32rem;
		margin: 0 auto;
		padding: 1.25rem;
	}
</style>
