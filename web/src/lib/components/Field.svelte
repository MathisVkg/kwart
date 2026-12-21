<script lang="ts">
	import type { HTMLInputAttributes } from 'svelte/elements';

	interface Props extends HTMLInputAttributes {
		name: string;
		label: string;
		help?: string;
		/** Id of the message that explains what is wrong with this field. */
		problem?: string;
	}

	let { name, label, help, problem, ...rest }: Props = $props();

	const describedBy = $derived([help && `${name}-help`, problem].filter(Boolean).join(' ') || undefined);
</script>

<div class="field">
	<label for={name}>{label}</label>
	<input id={name} {name} required aria-describedby={describedBy} aria-invalid={problem ? 'true' : undefined} {...rest} />
	{#if help}<p id="{name}-help">{help}</p>{/if}
</div>

<style>
	.field {
		display: grid;
	}

	label,
	p {
		color: var(--text-muted);
		font-size: 0.9rem;
	}

	p {
		padding-top: 0.5rem;
	}

	input {
		width: 100%;
		min-height: 48px;
		padding: 0.6rem 0;
		border: 0;
		border-bottom: 1px solid var(--line-strong);
		border-radius: 0;
		background: none;
		font-size: 1.06rem;
	}

	input[aria-invalid] {
		border-bottom: 2px solid var(--out-text);
	}

	input::placeholder {
		color: var(--text-muted);
		opacity: 1;
	}

	/* The browser's own background for remembered values ignores the theme. */
	input:autofill {
		box-shadow: inset 0 0 0 100px var(--bg);
		-webkit-text-fill-color: var(--text);
	}
</style>
