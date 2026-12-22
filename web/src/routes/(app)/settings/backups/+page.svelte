<script lang="ts">
	import { enhance } from '$app/forms';
	import { invalidateAll } from '$app/navigation';
	import { onNas, onServer, runProblem } from '#lib/backups.ts';
	import Problem from '#lib/components/Problem.svelte';
	import { formatMoment, formatSize } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	let { data } = $props();
	const backups = $derived(data.backups);
	const moment = (at: string | null) => (at ? formatMoment(at) : t('backups.never'));

	// While a backup runs, the page follows it.
	$effect(() => {
		if (!backups.busy) return;
		const timer = setTimeout(() => invalidateAll(), 2000);
		return () => clearTimeout(timer);
	});
</script>

<svelte:head><title>{t('app.title', { page: t('backups.title') })}</title></svelte:head>

<div class="page">
	<p><a href="/settings">{t('settings.back')}</a></p>
	<h1>{t('backups.title')}</h1>
	<p class="muted intro">{t('backups.intro')}</p>
	<dl>
		<div><dt>{t('backups.lastHere')}</dt><dd>{moment(backups.here)}</dd></div>
		<div><dt>{t('backups.lastNas')}</dt><dd>{moment(backups.nas)}</dd></div>
		<div>
			<dt>{t('backups.lastCheck')}</dt>
			<dd class={{ bad: backups.check?.state === 'failed' }}>
				{backups.check ? t(`backups.check.${backups.check.state}`, { at: formatMoment(backups.check.at) }) : t('backups.never')}
			</dd>
		</div>
	</dl>
	<Problem text={backups.silent ? t('backups.silent') : null} />
	<form method="POST" use:enhance>
		<button class="button" disabled={backups.busy}>{t(backups.busy ? 'backups.busy' : 'backups.now')}</button>
		<span class="visually-hidden" role="status">{backups.busy ? t('backups.busy') : ''}</span>
	</form>

	<h2>{t('backups.recent')}</h2>
	{#if backups.runs.length}
		<table>
			<thead>
				<tr>
					<th>{t('backups.time')}</th><th>{t('backups.what')}</th><th class="number">{t('backups.size')}</th>
					<th>{t('backups.server')}</th><th>{t('backups.nas')}</th>
				</tr>
			</thead>
			<tbody>
				{#each backups.runs as run (run.id)}
					{const problem = $derived(runProblem(run))}
					<tr class={{ last: !problem }}>
						<td class="time">{formatMoment(run.at)}</td>
						<td class="what">{t(`backups.reasons.${run.reason}`)}</td>
						<td class="number">{run.size === null ? '' : formatSize(run.size)}</td>
						<td class={{ bad: run.state === 'failed' }} data-label={onServer(run) && t('backups.server')}>{onServer(run)}</td>
						<td class={{ bad: run.nas === 'waiting' || run.nas === 'missed' || (run.kind === 'check' && run.state === 'failed') }} data-label={onNas(run) && t(run.kind === 'check' ? 'backups.result' : 'backups.nas')}>
							{onNas(run)}
						</td>
					</tr>
					{#if problem}<tr class="problem"><td colspan="5">{problem}</td></tr>{/if}
				{/each}
			</tbody>
		</table>
	{:else}
		<p class="muted">{t('backups.none')}</p>
	{/if}
	<p class="muted intro">{t('backups.restore')}</p>
</div>

<style>
	.page {
		max-width: 860px;
	}

	.intro {
		max-width: 40rem;
	}

	h2 {
		margin-top: 1.4rem;
	}

	dl {
		margin: 0;
	}

	dl div {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		gap: 0 1rem;
		padding-block: 0.7rem;
		border-bottom: 1px solid var(--line);
	}

	dd {
		margin: 0;
		font-weight: 700;
	}

	.bad {
		color: var(--out-text);
		font-weight: 700;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		font-variant-numeric: tabular-nums;
	}

	th {
		color: var(--text-muted);
		font-weight: 400;
		text-align: left;
	}

	th,
	td {
		padding: 0.6rem 1.2rem 0.6rem 0;
		border-bottom: 1px solid var(--line);
	}

	th:last-child,
	td:last-child {
		padding-right: 0;
	}

	.number {
		text-align: right;
		white-space: nowrap;
	}

	.time {
		white-space: nowrap;
	}

	tbody tr:not(.last, .problem) td {
		padding-bottom: 0.1rem;
		border-bottom: 0;
	}

	.problem td {
		padding-top: 0;
		color: var(--text-muted);
	}

	@media (max-width: 719px) {
		table,
		tbody {
			display: block;
		}

		thead {
			display: none;
		}

		tr {
			display: grid;
			grid-template-columns: minmax(0, 1fr) auto;
			gap: 0.1rem 1rem;
			padding-block: 0.7rem;
			border-bottom: 1px solid var(--line);
		}

		tbody tr td,
		tbody tr:not(.last, .problem) td {
			padding: 0;
			border: 0;
		}

		tr:not(.last, .problem) {
			padding-bottom: 0;
			border-bottom: 0;
		}

		tr.problem {
			padding-top: 0.2rem;
		}

		.problem td {
			grid-column: 1 / -1;
		}

		.what {
			grid-row: 1;
			font-weight: 700;
		}

		.time {
			grid-row: 1;
			grid-column: 2;
		}

		.number {
			grid-row: 2;
			grid-column: 2;
		}

		td[data-label]:not([data-label=''])::before {
			content: attr(data-label) ': ';
			color: var(--text-muted);
			font-weight: 400;
		}

		td:empty {
			display: none;
		}
	}
</style>
