<script lang="ts">
	import ManualForm from '#lib/components/ManualForm.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
</script>

<svelte:head><title>{t('app.title', { page: t('manual.title') })}</title></svelte:head>

<ManualForm title={t('manual.title')} choices={data.choices} today={data.today} result={form} back={data.back} />
