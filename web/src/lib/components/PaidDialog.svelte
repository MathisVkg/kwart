<script lang="ts">
	import { enhance } from '$app/forms';
	import Control from '#lib/components/Control.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import { problemText } from '#lib/documents.ts';
	import { proposedPayment, type Payment } from '#lib/entries.ts';
	import { formatDate, parseDate } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	/** Asks when an entry was paid, and proposes the due date when it has passed, otherwise today. The page has a form action `paid`. */
	let { today, onpaid }: { today: string; onpaid?: (id: number) => void } = $props();

	let dialog = $state<HTMLDialogElement>()!;
	let entry = $state<{ id: number; name: string } | null>(null);
	let typed = $state('');
	let problem = $state<string | null>(null);
	const iso = $derived(parseDate(typed));

	export function ask(one: { id: number; name: string; payment: Payment }) {
		entry = one;
		typed = formatDate(proposedPayment(one.payment, today));
		problem = null;
		dialog.showModal();
	}
</script>

<dialog class="small" bind:this={dialog} aria-labelledby="paid-title">
	<form
		method="POST"
		action="?/paid"
		use:enhance={({ cancel, formData }) => {
			problem = !iso ? t('paid.date') : iso > today ? problemText('paid_future') : null;
			if (problem) {
				document.getElementById('paid-on')?.focus();
				return cancel();
			}
			formData.set('date', iso!);
			return async ({ result, update }) => {
				if (result.type === 'failure') {
					problem = String(result.data?.problem);
					return;
				}
				dialog.close();
				await update({ reset: false, navigate: false });
				if (entry) onpaid?.(entry.id);
			};
		}}
	>
		<h2 id="paid-title">{t('paid.title', { name: entry?.name ?? '' })}</h2>
		<input type="hidden" name="id" value={entry?.id} />
		<Control id="paid-on" label={t('paid.on')} bind:value={typed} placeholder={t('review.datePlaceholder')} wrong={!!problem} />
		<Problem text={problem} />
		<div class="choices">
			<button class="button">{t('paid.yes')}</button>
			<button type="button" class="button quiet" onclick={() => dialog.close()}>{t('manual.cancel')}</button>
		</div>
	</form>
</dialog>

<style>
	form {
		display: grid;
		gap: 1.1rem;
	}
</style>
