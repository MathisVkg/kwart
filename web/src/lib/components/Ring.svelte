<script lang="ts">
	import type { Snippet } from 'svelte';
	import { ringQuarter } from '#lib/shapes.ts';

	interface Props {
		/** Width of the band, for a ring of 100 across. */
		band: number;
		/** Half the space between two quarters, in degrees. */
		gap: number;
		/** The quarter shown in colour, 0 to 3, and how much of it, from 0 to 1. */
		highlight?: number;
		filled?: number;
		labels?: string[];
		/** Makes the quarters links. Without an address, a quarter is disabled. */
		links?: { name: string; href: string | null }[];
		children: Snippet;
	}

	let { band, gap, highlight, filled = 1, labels = [], links, children }: Props = $props();

	const id = $props.id();
	const shape = (i: number, part = 1) => ringQuarter(i, 50, 50 - band, gap, part);
	const middle = $derived((50 - band / 2) * Math.SQRT1_2);
</script>

{#snippet label(i: number, attributes: Record<string, string>)}
	<text {...attributes} x={i < 2 ? middle : -middle} y={i === 0 || i === 3 ? -middle : middle} dy="0.35em">{labels[i]}</text>
{/snippet}

{#snippet quarter(i: number)}
	{#if i === highlight}
		<path d={shape(i)} class="rest" />
		{#if filled > 0}<path d={shape(i, filled)} class="highlight" />{/if}
		{#if labels[i]}
			<!-- Written twice: the colour that reads well on the filled part shows only there. -->
			{@render label(i, { class: 'on-rest' })}
			{#if filled > 0}
				<clipPath id="{id}-filled"><path d={shape(i, filled)} /></clipPath>
				<g clip-path="url(#{id}-filled)" aria-hidden="true">{@render label(i, { class: 'on-highlight' })}</g>
			{/if}
		{/if}
	{:else}
		<path d={shape(i)} class="track" />
		{#if labels[i]}{@render label(i, {})}{/if}
	{/if}
{/snippet}

<div class="ring">
	<svg viewBox="-50 -50 100 100" aria-hidden={links ? undefined : 'true'}>
		{#each [0, 1, 2, 3] as i (i)}
			{#if links}
				{const { name, href } = $derived(links[i])}
				{#if href}
					<a {href} aria-label={name} aria-current={i === highlight ? 'true' : undefined} data-sveltekit-reset="false">{@render quarter(i)}</a>
				{:else}
					<g class="disabled" role="link" aria-disabled="true" aria-label={name}>{@render quarter(i)}</g>
				{/if}
			{:else}
				{@render quarter(i)}
			{/if}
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
		overflow: visible;
	}

	.highlight {
		fill: var(--accent);
	}

	.track {
		fill: var(--track);
	}

	.rest {
		fill: var(--accent-dim);
	}

	text {
		fill: var(--text-muted);
		font-size: 4.3px;
		font-weight: 700;
		text-anchor: middle;
	}

	.on-rest {
		fill: var(--text);
	}

	/* An edge of the page's colour: on the dark orange alone, the letters wouldn't stand out enough. */
	:global([data-theme='dark']) .on-rest {
		stroke: var(--bg);
		stroke-width: 1px;
		paint-order: stroke;
	}

	.on-highlight {
		fill: var(--on-accent);
	}

	a:hover text:not([class*='on-']) {
		fill: var(--text);
		text-decoration: underline;
	}

	/* The outline of a link here would be a square, so the quarter itself gets one. */
	a:focus-visible {
		outline: none;
	}

	a:focus-visible > path:first-of-type {
		stroke: var(--text);
		stroke-width: 1.8;
	}

	.disabled {
		opacity: 0.55;
	}

	/* Lies over the ring, which stays clickable. */
	.centre {
		position: absolute;
		inset: 0;
		display: grid;
		place-content: center;
		text-align: center;
		pointer-events: none;
	}
</style>
