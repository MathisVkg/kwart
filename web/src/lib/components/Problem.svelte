<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';

	let { text }: { text?: string | null } = $props();
</script>

{#if text}
	<p id="problem" role="alert"><Icon name="alert" /><span>{text}</span></p>
{/if}

<style>
	p {
		display: flex;
		gap: 0.6rem;
		padding: 0.75rem 1rem;
		border: 1px solid var(--line-strong);
		border-radius: 10px;
		background: var(--panel);
		color: var(--out-text);
		font-weight: 600;
		--size: 22px;
	}
</style>
