<script lang="ts">
	import Field from '#lib/components/Field.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
	const problem = $derived(form?.problem ? 'problem' : undefined);
</script>

<svelte:head><title>{t('app.title', { page: t('signIn.title') })}</title></svelte:head>

<form method="POST" action="/sign-in" class="steps">
	<h1>{t('signIn.title')}</h1>
	<Problem text={form?.problem ?? data.expired} />
	<Field
		name="email"
		type="email"
		label={t('signIn.email')}
		placeholder={t('signIn.emailExample')}
		autocomplete="username"
		value={form?.email ?? ''}
		{problem}
	/>
	<Field name="password" type="password" label={t('signIn.password')} autocomplete="current-password" {problem} />
	<button class="button">{t('signIn.continue')}</button>
	<p class="muted">{t('signIn.next')}</p>
</form>
