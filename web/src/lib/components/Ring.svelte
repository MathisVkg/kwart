<script lang="ts">
	import type { Snippet } from 'svelte';
	import { ringQuarters } from '#lib/shapes.ts';

	interface Props {
		/** Width of the band, for a ring of 100 across. */
		band: number;
		/** Half the space between two quarters, in degrees. */
		gap: number;
		/** The quarter shown in colour, 0 to 3. */
		highlight?: number;
		/** Colour of the other quarters. */
		rest: 'track' | 'track-rest';
		labels?: string[];
		children: Snippet;
	}

	let { band, gap, highlight, rest, labels = [], children }: Props = $props();

	const quarters = $derived(ringQuarters(50, 50 - band, gap));
	const middle = $derived((50 - band / 2) * Math.SQRT1_2);
</script>

<div class="ring">
	<svg viewBox="-50 -50 100 100" aria-hidden="true">
		{#each quarters as path, i (i)}
			<path d={path} class={i === highlight ? 'highlight' : rest} />
		{/each}
		{#each labels as label, i (label)}
			<text x={i < 2 ? middle : -middle} y={i === 0 || i === 3 ? -middle : middle} dy="0.35em">{label}</text>
		{/each}
	</svg>
	<div class="centre">{@render children()}</div>
</div>

<style>
	.ring {
		position: relative;
		width: 100%;
		aspect-ratio: 1;
	}

	svg {
		display: block;
		width: 100%;
	}

	.highlight {
		fill: var(--out);
	}

	.track {
		fill: var(--track);
	}

	.track-rest {
		fill: var(--track-rest);
	}

	text {
		fill: var(--text-muted);
		font-size: 4.3px;
		font-weight: 700;
		text-anchor: middle;
	}

	.centre {
		position: absolute;
		inset: 0;
		display: grid;
		place-content: center;
		text-align: center;
	}
</style>
