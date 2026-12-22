<script lang="ts">
	import type { Snippet } from 'svelte';

	/** A question that waits for an answer: dark on orange, in both themes. Its buttons are `.yes` and `.other`. */
	interface Props {
		title: string;
		above?: string;
		children?: Snippet;
		choices?: Snippet;
	}
	let { title, above, children, choices }: Props = $props();
</script>

<section class="ask" aria-live="polite">
	{#if above}<p>{above}</p>{/if}
	<h2>{title}</h2>
	{@render children?.()}
	{#if choices}<div class="choices">{@render choices()}</div>{/if}
</section>

<style>
	.ask {
		--text: var(--ask-text);
		--text-muted: var(--ask-text);
		--line-strong: var(--ask-text);
		--out-text: var(--ask-text);
		--in-text: var(--ask-text);
		--action: var(--ask-text);
		--panel: var(--ask);
		--side: var(--ask-text);
		--side-text: var(--ask);
		--side-line: var(--ask-text);
		display: grid;
		gap: 0.3rem;
		padding: 1.6rem 1.75rem;
		border-radius: 18px;
		background: var(--ask);
		color: var(--ask-text);
	}

	h2 {
		font-size: clamp(1.5rem, 1.2rem + 1.2vw, 1.9rem);
		letter-spacing: -0.03em;
		overflow-wrap: anywhere;
	}

	.choices {
		display: flex;
		flex-wrap: wrap;
		gap: 0.7rem;
		margin-top: 1.1rem;
	}

	.ask :global(.yes) {
		border-color: var(--ask-text);
		background: var(--ask-text);
		color: var(--ask-paper);
	}

	.ask :global(.other) {
		border: 2px solid var(--ask-text);
		background: none;
		color: var(--ask-text);
	}

	@media (max-width: 719px) {
		.choices {
			flex-direction: column;
			align-items: flex-start;
		}
	}
</style>
