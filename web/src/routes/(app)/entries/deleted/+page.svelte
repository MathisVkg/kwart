<script lang="ts">
	import { enhance } from '$app/forms';
	import Problem from '#lib/components/Problem.svelte';
	import RestoreAsk from '#lib/components/RestoreAsk.svelte';
	import { signed } from '#lib/entries.ts';
	import { formatAmount, formatDate } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';
	import { stay } from '#lib/stay.ts';

	let { data, form } = $props();
	let closed = $state.raw<unknown>(null);
	const asked = $derived(form?.duplicate && closed !== form ? form : null);
</script>

<svelte:head><title>{t('app.title', { page: t('deleted.title') })}</title></svelte:head>

<div class="page">
	<p><a href={data.back}>{t('entry.back')}</a></p>
	<h1>{t('deleted.title')}</h1>
	<p class="muted">{t('deleted.help')}</p>
	{#if asked?.duplicate}
		<RestoreAsk id={asked.restoring} duplicate={asked.duplicate} onclose={() => (closed = form)} />
	{:else if form?.problem && !form.duplicate}
		<Problem text={form.problem} />
	{/if}
	{#if data.entries.length}
		<ul>
			{#each data.entries as entry (entry.id)}
				<li>
					<div class="about">
						<strong>{entry.name}</strong>
						<p class="muted">
							{t('deleted.about', { date: formatDate(entry.date), total: formatAmount(signed(entry), { sign: 'always' }) })}
						</p>
					</div>
					<p>{t(entry.days_left === 1 ? 'deleted.lastDay' : 'deleted.days', { date: formatDate(entry.deleted), count: entry.days_left })}</p>
					<form method="POST" action="?/restore" use:enhance={stay}>
						<input type="hidden" name="id" value={entry.id} />
						<button class="button quiet" aria-label={t('deleted.restoreOne', { name: entry.name })}>{t('deleted.restore')}</button>
					</form>
				</li>
			{/each}
		</ul>
	{:else}
		<p>{t('deleted.empty')}</p>
	{/if}
</div>

<style>
	.page {
		max-width: 900px;
	}

	ul {
		list-style: none;
	}

	li {
		display: grid;
		grid-template-columns: minmax(0, 1fr) auto auto;
		align-items: center;
		gap: 0.6rem 1.8rem;
		padding-block: 0.9rem;
		border-bottom: 1px solid var(--line);
	}

	.about {
		overflow-wrap: anywhere;
	}

	@media (max-width: 719px) {
		li {
			grid-template-columns: minmax(0, 1fr) auto;
		}

		.about {
			grid-column: 1 / -1;
		}
	}
</style>
