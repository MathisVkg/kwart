<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon from '#lib/components/Icon.svelte';
	import { t } from '#lib/i18n/index.ts';

	/** A question that waits for an answer: a normal panel, with an orange label and one orange button. Its main button is `.yes`, the others are `.quiet`. */
	interface Props {
		title: string;
		above?: string;
		children?: Snippet;
		choices?: Snippet;
	}
	let { title, above = t('review.one'), children, choices }: Props = $props();
</script>

<section class="ask" aria-live="polite">
	<p class="label"><Icon name="clock" />{above}</p>
	<h2>{title}</h2>
	{@render children?.()}
	{#if choices}<div class="choices">{@render choices()}</div>{/if}
</section>

<style>
	.ask {
		display: grid;
		gap: 0.3rem;
		padding: 1.6rem 1.75rem;
		border-radius: 18px;
		background: var(--panel);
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

	@media (max-width: 719px) {
		.choices {
			flex-direction: column;
			align-items: flex-start;
		}
	}
</style>
