<script lang="ts">
	import { untrack } from 'svelte';
	import { enhance } from '$app/forms';
	import Control from '#lib/components/Control.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import { percent } from '#lib/entry-form.svelte.ts';
	import { parsePercent } from '#lib/format.ts';
	import { categoryName, t } from '#lib/i18n/index.ts';

	let { data, form } = $props();
	const typed = $state(untrack(() => Object.fromEntries(data.categories.map((one) => [one.key, percent(one.deductible)]))));
	let tried = $state(false);
	const wrong = $derived(data.categories.map((one) => one.key).filter((key) => (tried || form?.wrong?.includes(key)) && parsePercent(typed[key]) === null));
</script>

<svelte:head><title>{t('app.title', { page: t('categorySettings.title') })}</title></svelte:head>

<div class="page">
	<p><a href="/settings">{t('settings.back')}</a></p>
	<h1>{t('categorySettings.title')}</h1>
	<p class="notice">{t('categorySettings.accountant')}</p>
	<p class="muted">{t('categorySettings.intro')}</p>
	{#if data.saved && !wrong.length}<p class="notice" role="status">{t('company.saved')}</p>{/if}
	<form
		method="POST"
		use:enhance={({ cancel }) => {
			tried = true;
			if (wrong.length) {
				cancel();
				document.getElementById(`category-${wrong[0]}`)?.focus();
			}
			return ({ update }) => update({ reset: false });
		}}
	>
		<div class="fields">
			{#each data.categories as { key } (key)}
				<Control id="category-{key}" label={categoryName(key)} bind:value={typed[key]} numeric maxlength={8} wrong={wrong.includes(key)} extra={{ name: key }} />
			{/each}
		</div>
		<Problem text={wrong.length ? t('categorySettings.wrong') : null} />
		<div><button class="button">{t('company.save')}</button></div>
	</form>
</div>

<style>
	.page {
		max-width: 666px;
	}

	form {
		display: grid;
		gap: 1.4rem;
	}

	.fields {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(min(100%, 230px), 1fr));
		gap: 1.2rem 2rem;
	}
</style>
