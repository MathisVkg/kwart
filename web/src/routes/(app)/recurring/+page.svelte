<script lang="ts">
	import Empty from '#lib/components/Empty.svelte';
	import { t } from '#lib/i18n/index.ts';
</script>

<svelte:head><title>{t('app.title', { page: t('recurring.title') })}</title></svelte:head>

<div class="page">
	<h1>{t('recurring.title')}</h1>
	<Empty title={t('recurring.empty')} help={t('recurring.emptyHelp')} add={t('recurring.add')} />
</div>
