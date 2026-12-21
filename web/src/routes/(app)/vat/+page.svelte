<script lang="ts">
	import Empty from '#lib/components/Empty.svelte';
	import { t } from '#lib/i18n/index.ts';
</script>

<svelte:head><title>{t('app.title', { page: t('vat.title') })}</title></svelte:head>

<div class="page">
	<h1>{t('vat.title')}</h1>
	<Empty title={t('vat.empty')} help={t('vat.emptyHelp')} add={t('vat.add')} />
</div>
