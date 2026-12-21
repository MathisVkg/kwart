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
		/** Shows those words in the document. */
		onnote?: () => void;
		/** Not found in the document. */
		missing?: boolean;
		wrong?: boolean;
		numeric?: boolean;
		placeholder?: string;
		maxlength?: number;
		onfocus?: () => void;
		onchange?: () => void;
		oninput?: () => void;
	}

	let {
		id, label, value = $bindable(), options, note, onnote, missing = false, wrong = false, numeric = false, placeholder, maxlength = 200,
		onfocus, onchange, oninput
	}: Props = $props();

	const notFound = $derived(missing && !value.trim());
	const shown = $derived(notFound ? t('review.missing') : note);
	const attributes = $derived({
		id,
		onfocus,
		onchange,
		oninput,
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
	{#if shown}
		<p id="{id}-note">
			{#if onnote && !notFound}<button type="button" class="link" onclick={onnote}>{shown}</button>{:else}{shown}{/if}
		</p>
	{/if}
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

	.link {
		padding: 0.15rem 0;
		text-align: left;
		text-decoration: underline;
		text-decoration-thickness: 1px;
		text-underline-offset: 2px;
	}

	.link:hover {
		color: var(--text);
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
