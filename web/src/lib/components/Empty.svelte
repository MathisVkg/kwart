<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		title: string;
		help: string;
		add: string;
		children?: Snippet;
	}

	let { title, help, add, children }: Props = $props();
</script>

<section>
	<h2>{title}</h2>
	<p class="muted">{help}</p>
	<a class="button" href="/add">{add}</a>
	{@render children?.()}
</section>

<style>
	section {
		display: grid;
		justify-items: center;
		gap: 0.75rem;
		padding: clamp(2.5rem, 9vw, 6rem) 1.25rem;
		border-radius: 18px;
		background: var(--panel);
		text-align: center;
	}

	h2 {
		font-size: 1.6rem;
	}

	p {
		max-width: 27rem;
		text-wrap: pretty;
	}

	.button {
		margin-top: 0.75rem;
	}
</style>
