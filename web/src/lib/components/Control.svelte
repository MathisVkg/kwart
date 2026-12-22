<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { HTMLInputAttributes } from 'svelte/elements';
	import { t } from '#lib/i18n/index.ts';

	/** One field of an entry: a text or a choice, with a note under it, such as the words it was read from. */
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
		/** Several lines of text. */
		multiline?: boolean;
		/** For a field that suggests values, with the suggestions as children. */
		extra?: HTMLInputAttributes;
		children?: Snippet;
	}

	let {
		id, label, value = $bindable(), options, note, onnote, missing = false, wrong = false, numeric = false, placeholder, maxlength = 200,
		onfocus, onchange, oninput, multiline = false, extra, children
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
	{:else if multiline}
		<textarea bind:value {...attributes} {maxlength} rows="2"></textarea>
	{:else}
		<input bind:value {...attributes} {...extra} {placeholder} {maxlength} inputmode={numeric ? 'decimal' : undefined} autocomplete="off" />
	{/if}
	{@render children?.()}
	{#if shown}
		<p id="{id}-note">
			{#if onnote && !notFound}<button type="button" class="link" onclick={onnote}>{shown}</button>{:else}{shown}{/if}
		</p>
	{/if}
</div>

<style>
	.control {
		position: relative;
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

	input,
	textarea,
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

	textarea {
		resize: vertical;
		font-weight: 400;
		field-sizing: content;
	}

	:is(input, textarea, select):focus-visible {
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

	/* Not an error: something is left for the user to fill in. */
	.notFound :is(input, select) {
		border-bottom-color: var(--accent-text);
	}

	.notFound p {
		color: var(--accent-text);
	}
</style>
