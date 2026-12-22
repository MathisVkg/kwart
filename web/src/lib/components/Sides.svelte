<script lang="ts">
	import type { Direction } from '#lib/documents.ts';
	import { t } from '#lib/i18n/index.ts';

	/** Money out or money in. The chosen side has its own colour, and is bold. */
	interface Props {
		direction: Direction;
		/** Of the radio buttons, different for each copy on a page. */
		name?: string;
		onchange?: () => void;
	}
	let { direction = $bindable(), name = 'direction', onchange }: Props = $props();
</script>

<fieldset class="sides">
	<legend class="visually-hidden">{t('review.group')}</legend>
	{#each ['out', 'in'] as const as side (side)}
		<label class={[side, { on: direction === side }]}>
			<input type="radio" {name} value={side} bind:group={direction} {onchange} />
			{t(side === 'in' ? 'review.moneyIn' : 'review.moneyOut')}
		</label>
	{/each}
</fieldset>

<style>
	.sides {
		display: grid;
		grid-template-columns: 1fr 1fr;
		justify-self: start;
		gap: 4px;
		width: fit-content;
		min-width: 0;
		margin: 0;
		padding: 4px;
		border: 1px solid var(--side-line, var(--panel));
		border-radius: 12px;
		background: var(--panel);
	}

	label {
		position: relative;
		display: grid;
		place-items: center;
		min-width: 8rem;
		min-height: 44px;
		padding: 0 1.2rem;
		border-radius: 9px;
		color: var(--text-muted);
		white-space: nowrap;
	}

	.on {
		font-weight: 700;
	}

	/* On the question panel, which has its own colours, --side-… replaces them. */
	.out.on {
		background: var(--side, var(--out-soft));
		color: var(--side-text, var(--out-text));
	}

	.in.on {
		background: var(--side, var(--in-soft));
		color: var(--side-text, var(--in-text));
	}

	input {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		margin: 0;
		opacity: 0;
		cursor: pointer;
	}

	label:has(:focus-visible) {
		outline: 3px solid var(--in-text);
		outline-offset: 2px;
	}
</style>
