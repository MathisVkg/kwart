<script lang="ts">
	import { page } from '$app/state';
	import { t } from '#lib/i18n/index.ts';

	/** One quiet line for an invoice from before the start date (spec 5.6). It asks nothing. */
	let { date }: { date: string | null } = $props();
	const early = $derived(!!date && !!page.data.startDate && date < page.data.startDate);
</script>

<p class={['muted', { 'visually-hidden': !early }]} role="status">{early ? t('review.beforeStart') : ''}</p>
