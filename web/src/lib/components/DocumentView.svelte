<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import { fieldName, type FieldName, type Place, type ReadLine, type Review } from '#lib/documents.ts';
	import { formatAmount, formatDate, formatPercent } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	/**
	 * The pages as images, or a summary of a Peppol file. `mark` is the field whose words are highlighted.
	 * Beside the form it can open over the whole window (`onfull`), and there it can close (`onclose`).
	 */
	interface Props {
		review: Review;
		/** Where each field is printed, for the side that was chosen. */
		places: Partial<Record<FieldName, Place | null>>;
		mark: FieldName | null;
		start?: Place | null;
		onfull?: () => void;
		onclose?: () => void;
	}
	let { review, places, mark, start = null, onfull, onclose }: Props = $props();

	const place = $derived(mark && places[mark]);
	const amount = (cents: number) => formatAmount(cents, { symbol: false });
	const value = (name: FieldName) => review.fields[name].value;
	const facts = $derived(
		review.summary
			? [
					[t('document.supplier'), review.summary.supplier],
					[t('document.customer'), review.summary.customer],
					[fieldName('invoice_number'), value('invoice_number')],
					[fieldName('invoice_date'), value('invoice_date') && formatDate(value('invoice_date'))],
					[fieldName('due_date'), value('due_date') && formatDate(value('due_date'))],
					...((value('vat_lines') ?? []) as ReadLine[]).map(([net, rate, vat]) => [
						t('document.vatLine', { rate: formatPercent(rate) }),
						t('document.vatOf', { net: amount(net), vat: amount(vat) })
					]),
					[fieldName('total'), value('total') !== null && `${amount(value('total'))} ${value('currency') ?? ''}`]
				].filter(([, text]) => text)
			: []
	);
	const numbers = $derived(Array.from({ length: review.pages }, (_, i) => i + 1));

	// --- Zoom and move. The browser does the scrolling, so touch, wheel, scrollbars and arrow keys work by themselves.
	const LEVELS = [1, 1.25, 1.5, 2, 2.5, 3, 4];
	const MOST = 4;
	const SHARP_FROM = 1.5;
	const READING_WIDTH = 1200; // a page this wide, in pixels on the screen, reads easily

	let box = $state<HTMLElement>();
	let stack = $state<HTMLElement>();
	let zoom = $state(1);
	let sharp = $state<Record<number, boolean>>({});
	const asked = new Set<number>();
	let timer: ReturnType<typeof setTimeout> | undefined;

	const address = (number: number, large: boolean) => `/add/${review.id}/page/${number}${large ? '?large' : ''}`;

	/** Changes the size, and keeps the point at x, y of the viewer where it is. */
	function zoomTo(wanted: number, x = box!.clientWidth / 2, y = box!.clientHeight / 2) {
		if (!box || !stack) return;
		const next = Math.min(MOST, Math.max(1, wanted));
		const [left, top] = [(box.scrollLeft + x) / zoom, (box.scrollTop + y) / zoom];
		zoom = next;
		stack.style.setProperty('--zoom', String(next)); // at once, so the new size counts below
		box.scrollLeft = left * next - x;
		box.scrollTop = top * next - y;
		soon();
	}

	const step = (direction: 1 | -1) =>
		zoomTo(direction > 0 ? (LEVELS.find((level) => level > zoom + 0.01) ?? MOST) : (LEVELS.findLast((level) => level < zoom - 0.01) ?? 1));

	/** Sharper images for the pages on the screen, once it is still. */
	function soon() {
		clearTimeout(timer);
		timer = setTimeout(sharpen, 150);
	}

	async function sharpen() {
		if (!box || !stack) return;
		const stretched = stack.clientWidth * devicePixelRatio > 1800 && !!onclose;
		if (zoom <= SHARP_FROM && !stretched) return;
		const view = box.getBoundingClientRect();
		for (const sheet of stack.children as HTMLCollectionOf<HTMLElement>) {
			const { top, bottom } = sheet.getBoundingClientRect();
			const number = Number(sheet.dataset.page);
			if (bottom < view.top || top > view.bottom || asked.has(number)) continue;
			asked.add(number);
			const image = new Image();
			image.src = address(number, true);
			image.decode().then(() => (sharp[number] = true), () => asked.delete(number)); // the normal image stays until then
		}
	}

	/** Not on a phone, where the document only opens over the whole window. */
	export const visible = () => !!box?.clientWidth;

	/** Brings the words of a field into view, large enough to read. */
	export async function goTo([number, x, y, width, height]: Place) {
		if (!box || !stack) return;
		// The height of the pages before it has to be known first.
		const images = [...stack.querySelectorAll('img')].slice(0, number);
		for (const image of images) image.loading = 'eager';
		await Promise.allSettled(images.map((image) => image.decode()));
		const sheet = stack.children[number - 1] as HTMLElement | undefined;
		if (!box || !sheet) return;
		zoomTo(Math.min(Math.max(zoom, READING_WIDTH / box.clientWidth), 900 / Math.max(width, 1)));
		box.scrollLeft = sheet.offsetLeft + (sheet.offsetWidth * (x + width / 2)) / 1000 - box.clientWidth / 2;
		box.scrollTop = sheet.offsetTop + (sheet.offsetHeight * (y + height / 2)) / 1000 - box.clientHeight / 2;
	}

	onMount(() => {
		if (start) goTo(untrack(() => start!));
		else soon();
		return () => clearTimeout(timer);
	});

	/** What the browser doesn't do by itself: Ctrl and the wheel, two fingers, and dragging with the mouse. */
	function gestures(element: HTMLElement) {
		const inside = (x: number, y: number): [number, number] => {
			const { left, top } = element.getBoundingClientRect();
			return [x - left, y - top];
		};
		const fingers = ({ touches: [a, b] }: TouchEvent) => ({
			apart: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) || 1,
			middle: inside((a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2)
		});
		const listening = new AbortController();
		const { signal } = listening;
		let pinch: { apart: number; zoom: number; middle: [number, number] } | null = null;
		let drag: { x: number; y: number; left: number; top: number } | null = null;
		const firm = { passive: false, signal };

		element.addEventListener('wheel', (event) => {
			if (!event.ctrlKey) return; // plain scrolling
			event.preventDefault();
			const lines = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 33 : 1;
			zoomTo(zoom * Math.exp(-event.deltaY * lines * 0.002), ...inside(event.clientX, event.clientY));
		}, firm);
		element.addEventListener('touchstart', (event) => {
			if (event.touches.length !== 2) return;
			event.preventDefault();
			const { apart, middle } = fingers(event);
			pinch = { apart, middle, zoom };
		}, firm);
		element.addEventListener('touchmove', (event) => {
			if (!pinch || event.touches.length !== 2) return;
			event.preventDefault();
			const { apart, middle } = fingers(event);
			element.scrollLeft -= middle[0] - pinch.middle[0];
			element.scrollTop -= middle[1] - pinch.middle[1];
			pinch.middle = middle;
			zoomTo((pinch.zoom * apart) / pinch.apart, ...middle);
		}, firm);
		for (const end of ['touchend', 'touchcancel'] as const) element.addEventListener(end, () => (pinch = null), { signal });

		element.addEventListener('pointerdown', (event) => {
			const [x, y] = inside(event.clientX, event.clientY);
			if (event.pointerType !== 'mouse' || event.button || x > element.clientWidth || y > element.clientHeight) return; // a scrollbar
			drag = { x: event.clientX, y: event.clientY, left: element.scrollLeft, top: element.scrollTop };
			element.setPointerCapture(event.pointerId);
		}, { signal });
		element.addEventListener('pointermove', (event) => {
			if (!drag) return;
			element.scrollLeft = drag.left - (event.clientX - drag.x);
			element.scrollTop = drag.top - (event.clientY - drag.y);
		}, { signal });
		for (const end of ['pointerup', 'pointercancel'] as const) element.addEventListener(end, () => (drag = null), { signal });
		return () => listening.abort();
	}
</script>

{#snippet tool(label: string, shape: string, act: () => void, off: boolean)}
	<button type="button" class="tool" aria-label={label} title={label} aria-disabled={off} onclick={() => off || act()}>
		<svg class="icon" viewBox="0 0 20 20" aria-hidden="true"><path d={shape} /></svg>
	</button>
{/snippet}

<div class={['document', { full: onclose }]}>
	{#if review.pages || onclose}
		<div class="tools" role="group" aria-label={t('document.tools')}>
			{#if review.pages}
				{@render tool(t('document.zoomOut'), 'M4 10h12', () => step(-1), zoom <= 1)}
				<output>{formatPercent(Math.round(zoom * 100) * 100)}</output>
				{@render tool(t('document.zoomIn'), 'M4 10h12M10 4v12', () => step(1), zoom >= MOST)}
				<button type="button" class="tool" onclick={() => zoomTo(1)}>{t('document.fitWidth')}</button>
			{/if}
			{#if onfull}
				<button type="button" class="tool last" onclick={onfull}>{t('document.fullScreen')}</button>
			{:else if onclose}
				<button type="button" class="tool last" onclick={onclose}>{t('review.close')}</button>
			{/if}
		</div>
	{/if}
	{#if review.summary}
		<section>
			<h2>{t('document.peppol')}</h2>
			<dl>
				{#each facts as [label, text], i (i)}<div><dt>{label}</dt><dd>{text}</dd></div>{/each}
			</dl>
			{#if review.summary.items.length}
				<h3>{t('document.lines')}</h3>
				<dl>
					{#each review.summary.items as item, i (i)}
						<div><dt>{item.name}</dt><dd>{item.net === null ? '' : amount(item.net)}</dd></div>
					{/each}
				</dl>
			{/if}
		</section>
	{:else if review.pages}
		<!-- It scrolls, so the keyboard must be able to reach it. -->
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<div class={['pages', { zoomed: zoom > 1 }]} role="group" aria-label={review.name} tabindex="0" bind:this={box} onscroll={soon} {@attach gestures}>
			<div class="stack" bind:this={stack}>
				{#each numbers as number (number)}
					<div class="sheet" data-page={number}>
						<img
							src={address(number, sharp[number])}
							alt={t('document.page', { number, count: review.pages })}
							loading={number === 1 ? 'eager' : 'lazy'}
							draggable="false"
						/>
						{#if place?.[0] === number}
							<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">
								<rect x={place[1] - 8} y={place[2] - 5} width={place[3] + 16} height={place[4] + 10} />
							</svg>
						{/if}
					</div>
				{/each}
			</div>
		</div>
	{:else}
		<section><p>{t(review.available ? 'document.noImage' : 'document.gone')}</p></section>
	{/if}
	<p class="muted">{review.name}. {t('document.reminder')}</p>
</div>

<style>
	.document {
		display: grid;
		grid-template-rows: auto;
		gap: 0.9rem;
		overflow-wrap: anywhere;
	}

	.full {
		grid-template-rows: auto minmax(0, 1fr) auto;
		height: 100%;
	}

	.tools {
		display: flex;
		align-items: center;
		gap: 0.4rem;
	}

	.tool {
		display: grid;
		place-items: center;
		min-width: 44px;
		min-height: 44px;
		padding: 0 0.9rem;
		border: 1px solid var(--line-strong);
		border-radius: 10px;
		background: none;
		font-weight: 700;
		white-space: nowrap;
		cursor: pointer;
	}

	.tool:has(svg) {
		padding: 0;
	}

	.tool[aria-disabled='true'] {
		border-color: var(--line);
		color: var(--text-muted);
		cursor: default;
	}

	.last {
		margin-left: auto;
	}

	output {
		min-width: 3.2rem;
		text-align: center;
		font-variant-numeric: tabular-nums;
	}

	.icon {
		position: static;
		width: 20px;
		height: 20px;
		fill: none;
		stroke: currentColor;
		stroke-width: 2.2;
		stroke-linecap: round;
	}

	section {
		display: grid;
		gap: 1rem;
		padding: 1.6rem;
		border-radius: 8px;
		background: var(--panel);
	}

	h3,
	dl {
		margin: 0;
	}

	h3 {
		font-size: 1rem;
	}

	dl div {
		display: flex;
		justify-content: space-between;
		gap: 1rem;
		padding-block: 0.5rem;
		border-bottom: 1px solid var(--line);
	}

	dt {
		color: var(--text-muted);
	}

	dd {
		margin: 0;
		font-weight: 700;
		text-align: right;
	}

	.pages {
		position: relative;
		max-height: calc(100dvh - var(--header) - 138px);
		overflow: auto;
		border: 1px solid var(--line);
		border-radius: 6px;
		touch-action: pan-x pan-y;
		user-select: none;
		-webkit-user-select: none;
	}

	.full .pages,
	.full section {
		max-height: none;
		overflow: auto;
	}

	.full .pages {
		overscroll-behavior: contain;
	}

	.zoomed {
		cursor: grab;
	}

	.zoomed:active {
		cursor: grabbing;
	}

	/* Everything grows together, so a point of the page stays where it is while zooming. */
	.stack {
		--zoom: 1;
		display: grid;
		gap: calc(12px * var(--zoom));
		width: calc(100% * var(--zoom));
	}

	.sheet {
		position: relative;
	}

	img {
		display: block;
		width: 100%;
		min-height: 200px;
	}

	.sheet svg {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
	}

	/* The words stay readable through it, on paper that is white in both themes. */
	rect {
		fill: var(--accent);
		fill-opacity: 0.6;
		mix-blend-mode: multiply;
	}
</style>
