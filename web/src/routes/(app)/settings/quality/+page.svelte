<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';
	import Empty from '#lib/components/Empty.svelte';
	import { fieldName } from '#lib/documents.ts';
	import { formatPercent } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	let { data } = $props();
</script>

<svelte:head><title>{t('app.title', { page: t('quality.title') })}</title></svelte:head>

<div class="page">
	<h1>{t('quality.title')}</h1>
	<p class="muted intro">{t('quality.intro')}</p>
	{#if !data.quality.length}
		<Empty title={t('quality.empty')} help={t('quality.emptyHelp')} add={t('quality.add')} />
	{/if}
	<div class="types">
		{#each data.quality as type (type.type)}
			<section>
				<h2>{t(`quality.${type.type}`)}</h2>
				<div class="silent">
					<p class="number">{type.silent}</p>
					{#if type.silent}<p class="label"><Icon name="alert" />{t('quality.silent')}</p>{:else}<p><strong>{t('quality.silent')}</strong></p>{/if}
					<p>{t('quality.silentHelp')}</p>
					{#if type.silent}
						<ul>
							{#each type.silent_fields as { field, count } (field)}
								<li>{t('quality.times', { field: fieldName(field), count })}</li>
							{/each}
						</ul>
					{/if}
				</div>
				<dl>
					<div><dt>{t('quality.documents')}</dt><dd>{type.documents}</dd></div>
					<div><dt>{t('quality.changed')}</dt><dd>{formatPercent(type.changed)}</dd></div>
					{#if type.known}
						<div><dt>{t('quality.known')}</dt><dd>{t('quality.knownCount', { count: type.known.count, changed: type.known.changed })}</dd></div>
					{/if}
				</dl>
				<h3>{t('quality.most')}</h3>
				<ul class="muted">
					{#each type.most_changed as { field, count, share } (field)}
						<li>{t('quality.share', { field: fieldName(field), count, share: formatPercent(share) })}</li>
					{:else}
						<li>{t('quality.none')}</li>
					{/each}
				</ul>
			</section>
		{/each}
	</div>
</div>

<style>
	.intro {
		max-width: 40rem;
	}

	.types {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
		gap: 32px;
	}

	section {
		display: grid;
		align-content: start;
		gap: 0.9rem;
	}

	.silent {
		display: grid;
		gap: 0.3rem;
		padding: 1.25rem 1.4rem;
		border-radius: 18px;
		background: var(--panel);
	}

	.number {
		font-size: 3rem;
		font-weight: 800;
		font-stretch: 112%;
		line-height: 1;
	}

	dl,
	h3 {
		margin: 0;
	}

	dl div {
		display: flex;
		justify-content: space-between;
		padding-block: 0.7rem;
		border-bottom: 1px solid var(--line);
	}

	dd {
		margin: 0;
		font-weight: 700;
	}

	h3 {
		font-size: 1rem;
	}

	ul {
		list-style: none;
	}
</style>
