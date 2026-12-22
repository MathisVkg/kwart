<script lang="ts">
	import ReviewForm from '#lib/components/ReviewForm.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
</script>

<svelte:head><title>{t('app.title', { page: t('review.title') })}</title></svelte:head>

{#key data.review.id}<ReviewForm review={data.review} today={data.today} result={form} />{/key}
