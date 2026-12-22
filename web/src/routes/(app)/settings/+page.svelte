<script lang="ts">
	import CompanyForm from '#lib/components/CompanyForm.svelte';
	import ThemeSwitch from '#lib/components/ThemeSwitch.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
</script>

<svelte:head><title>{t('app.title', { page: t('settings.title') })}</title></svelte:head>

<div class="page">
	<h1>{t('settings.title')}</h1>
	<section>
		<h2>{t('company.title')}</h2>
		<p class="muted">{t('company.intro')}</p>
		{#if data.saved && !form}<p class="notice" role="status">{t('company.saved')}</p>{/if}
		<CompanyForm company={data.company} {form} />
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
