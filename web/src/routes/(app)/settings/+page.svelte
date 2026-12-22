<script lang="ts">
	import { enhance } from '$app/forms';
	import CompanyForm from '#lib/components/CompanyForm.svelte';
	import Field from '#lib/components/Field.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import ThemeSwitch from '#lib/components/ThemeSwitch.svelte';
	import { formatDate } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
	const wrongStart = $derived(form && 'startProblem' in form ? form : null);
</script>

<svelte:head><title>{t('app.title', { page: t('settings.title') })}</title></svelte:head>

<div class="page">
	<h1>{t('settings.title')}</h1>
	<section>
		<h2>{t('company.title')}</h2>
		<p class="muted">{t('company.intro')}</p>
		{#if data.saved && !form}<p class="notice" role="status">{t('company.saved')}</p>{/if}
		<CompanyForm action="?/company" company={data.company} form={form && 'field' in form ? form : null} />
	</section>
	<section>
		<h2>{t('settings.start')}</h2>
		<p class="muted">{t('settings.startHelp')}</p>
		{#if data.started && !form}<p class="notice" role="status">{t('settings.startSaved')}</p>{/if}
		<form class="steps" method="POST" action="?/start" use:enhance={() => ({ update }) => update({ reset: false })}>
			<Problem text={wrongStart?.startProblem} />
			<Field
				name="start" label={t('settings.start')} help={t('settings.startEmpty')} placeholder={t('review.datePlaceholder')} required={false} autocomplete="off" maxlength={20}
				value={wrongStart?.start ?? (data.startDate ? formatDate(data.startDate) : '')} problem={wrongStart ? 'problem' : undefined}
			/>
			<div><button class="button quiet">{t('settings.startSave')}</button></div>
		</form>
	</section>
	<section>
		<h2><a href="/settings/quality">{t('settings.quality')}</a></h2>
		<p class="muted">{t('settings.qualityHelp')}</p>
	</section>
	<section>
		<h2><a href="/settings/categories">{t('categorySettings.title')}</a></h2>
		<p class="muted">{t('settings.categoriesHelp')}</p>
	</section>
	<section>
		<h2><a href="/settings/backups">{t('backups.title')}</a></h2>
		<p class="muted">{t('settings.backupsHelp')}</p>
	</section>
	<section>
		<h2>{t('settings.account')}</h2>
		<p class="muted">{t('settings.signedIn', { email: data.email })}</p>
		<div class="choices">
			<ThemeSwitch />
			<form method="POST" action="/sign-out"><button class="link">{t('nav.signOut')}</button></form>
		</div>
	</section>
</div>

<style>
	.page {
		max-width: 560px;
		gap: 2.4rem;
	}

	section {
		display: grid;
		gap: 0.8rem;
	}

	p {
		overflow-wrap: anywhere;
	}

	.choices {
		display: flex;
		gap: 1.5rem;
	}
</style>
