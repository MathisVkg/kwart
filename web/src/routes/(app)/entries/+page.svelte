<script lang="ts">
	import Empty from '#lib/components/Empty.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data } = $props();
</script>

<svelte:head><title>{t('app.title', { page: t('entries.title') })}</title></svelte:head>

<div class="page">
	<h1>{t('entries.title')}</h1>
	<Empty title={data.count ? t('entries.count', { count: data.count }) : t('entries.empty')} help={data.count ? t('entries.countHelp') : t('entries.emptyHelp')} add={t('entries.add')} />
</div>
