<script lang="ts">
	import { t } from '#lib/i18n/index.ts';

	/** One field of the review: a text or a choice, with the words it was read from under it. */
	interface Props {
		id: string;
		label: string;
		value: string;
		options?: { value: string; label: string }[];
		/** Where the value comes from. */
		note?: string;
		/** Not found in the document. */
		missing?: boolean;
		wrong?: boolean;
		numeric?: boolean;
		placeholder?: string;
		maxlength?: number;
		onfocus?: () => void;
		onchange?: () => void;
	}

	let {
		id, label, value = $bindable(), options, note, missing = false, wrong = false, numeric = false, placeholder, maxlength = 200, onfocus, onchange
	}: Props = $props();

	const notFound = $derived(missing && !value.trim());
	const shown = $derived(notFound ? t('review.missing') : note);
	const attributes = $derived({
		id,
		onfocus,
		onchange,
		'aria-describedby': shown ? `${id}-note` : undefined,
		'aria-invalid': wrong ? ('true' as const) : undefined
	});
</script>

<div class={['control', { marked: notFound || wrong, notFound }]}>
	<label for={id}>{label}</label>
	{#if options}
		<select bind:value {...attributes}>
			{#if !options.some((option) => option.value === '')}<option value="" hidden>{t('review.choose')}</option>{/if}
			{#each options as option (option.value)}<option value={option.value}>{option.label}</option>{/each}
		</select>
	{:else}
		<input bind:value {...attributes} {placeholder} {maxlength} inputmode={numeric ? 'decimal' : undefined} autocomplete="off" />
	{/if}
	{#if shown}<p id="{id}-note">{shown}</p>{/if}
</div>

<style>
	.control {
		display: grid;
		align-content: start;
		min-width: 0;
	}

	label,
	p {
		color: var(--text-muted);
		font-size: 0.9rem;
	}

	p {
		padding-top: 0.3rem;
		font-size: 0.82rem;
		overflow-wrap: anywhere;
	}

	input,
	select {
		width: 100%;
		min-width: 0;
		min-height: 44px;
		padding: 0.4rem 0;
		border: 0;
		border-bottom: 1px solid var(--line-strong);
		border-radius: 0;
		background: none;
		font-size: 1.06rem;
		font-weight: 700;
		text-overflow: ellipsis;
	}

	:is(input, select):focus-visible {
		outline-offset: 0;
	}

	option {
		background: var(--panel);
		color: var(--text);
	}

	input::placeholder {
		color: var(--text-muted);
		font-weight: 400;
		opacity: 1;
	}

	.marked :is(input, select) {
		border-bottom: 2px solid var(--out-text);
	}

	.notFound p {
		color: var(--out-text);
	}
</style>
