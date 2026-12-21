<script lang="ts">
	import { enhance } from '$app/forms';
	import { t } from '#lib/i18n/index.ts';
	import Field from './Field.svelte';
	import Problem from './Problem.svelte';

	interface Props {
		action?: string;
		company: { name: string; vat_number: string } | null;
		form?: { name?: string; vat_number?: string; field?: string; problem?: string } | null;
	}

	let { action, company, form }: Props = $props();
	const problem = (field: string) => (form?.problem && form.field === field ? 'problem' : undefined);
</script>

<form method="POST" {action} class="steps" use:enhance={() => ({ update }) => update({ reset: false })}>
	<Problem text={form?.field ? form.problem : null} />
	<Field name="name" label={t('company.name')} autocomplete="organization" maxlength={200}
		value={form?.name ?? company?.name ?? ''} problem={problem('name')} />
	<Field name="vat" label={t('company.vat')} placeholder={t('company.vatExample')} autocomplete="off" maxlength={40}
		value={form?.vat_number ?? company?.vat_number ?? ''} problem={problem('vat')} />
	<div><button class="button">{t('company.save')}</button></div>
</form>
