<script lang="ts">
	import Field from '#lib/components/Field.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
	const problem = $derived(form?.problem ? 'problem' : undefined);
</script>

<svelte:head><title>{t('app.title', { page: t('code.title') })}</title></svelte:head>

<form method="POST" class="steps">
	<h1>{t('code.title')}</h1>
	<Problem text={form?.problem} />
	<!-- autofocus: the only field of the page, and the next thing to type after the password. -->
	{#if data.recovery}
		<Field
			name="code"
			label={t('code.recovery')}
			help={t('code.recoveryHelp')}
			autocomplete="off"
			autocapitalize="none"
			spellcheck="false"
			autofocus
			{problem}
		/>
	{:else}
		<Field
			name="code"
			label={t('code.code')}
			help={t('code.help')}
			autocomplete="one-time-code"
			inputmode="numeric"
			maxlength={7}
			autofocus
			{problem}
		/>
	{/if}
	<button class="button">{t('code.submit')}</button>
	<p class="choices muted">
		{#if data.recovery}
			<a href="/sign-in/code">{t('code.useApp')}</a>
		{:else}
			<a href="/sign-in/code?recovery">{t('code.useRecovery')}</a>
		{/if}
		<a href="/sign-in">{t('code.back')}</a>
	</p>
</form>

<style>
	.choices {
		display: flex;
		flex-wrap: wrap;
		gap: 0.5rem 1.5rem;
	}
</style>
