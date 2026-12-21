<script lang="ts">
	import Field from '#lib/components/Field.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
	const problem = (field: string) => (form?.field === field ? 'problem' : undefined);
</script>

<svelte:head><title>{t('app.title', { page: t('setup.title') })}</title></svelte:head>

<form method="POST" action="/setup" class="steps">
	<h1>{t('setup.title')}</h1>
	<p class="muted">{t('setup.intro')}</p>
	<Problem text={form?.problem ?? data.expired} />
	<Field
		name="email"
		type="email"
		label={t('signIn.email')}
		placeholder={t('signIn.emailExample')}
		autocomplete="username"
		value={form?.email ?? ''}
		problem={problem('email')}
	/>
	<Field
		name="password"
		type="password"
		label={t('signIn.password')}
		help={t('setup.passwordHelp')}
		minlength={12}
		autocomplete="new-password"
		problem={problem('password')}
	/>
	<Field
		name="repeat"
		type="password"
		label={t('setup.repeat')}
		autocomplete="new-password"
		problem={problem('repeat')}
	/>
	<button class="button">{t('setup.continue')}</button>
</form>
