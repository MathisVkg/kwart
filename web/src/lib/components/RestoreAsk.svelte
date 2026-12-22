<script lang="ts">
	import { enhance } from '$app/forms';
	import Ask from '#lib/components/Ask.svelte';
	import type { Known } from '#lib/documents.ts';
	import { formatAmount, formatDate } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';
	import { stay } from '#lib/stay.ts';

	/** Asked before a deleted entry comes back that now looks like another one. */
	let { id, duplicate, onclose }: { id: number; duplicate: Known; onclose: () => void } = $props();
	const known = $derived([duplicate.date && formatDate(duplicate.date), duplicate.total !== null && formatAmount(duplicate.total)].filter(Boolean).join(', '));
</script>

<Ask title={t('deleted.duplicate', { known })}>
	<p>
		{t(duplicate.reason === 'file' ? 'deleted.sameFile' : 'review.duplicateNumber')}
		<a href="/entries/{duplicate.id}">{t('add.seeEntry')}</a>
	</p>
	{#snippet choices()}
		<form method="POST" action="?/restore" use:enhance={stay}>
			<input type="hidden" name="id" value={id} />
			<input type="hidden" name="duplicate_ok" value="1" />
			<button class="button yes">{t('deleted.anyway')}</button>
		</form>
		<button type="button" class="button quiet" onclick={onclose}>{t('deleted.leave')}</button>
	{/snippet}
</Ask>
