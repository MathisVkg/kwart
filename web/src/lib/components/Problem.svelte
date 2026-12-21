<script lang="ts">
	let { text }: { text?: string | null } = $props();
</script>

{#if text}
	<p id="problem" role="alert">{text}</p>
{/if}

<style>
	p {
		padding: 0.75rem 1rem;
		border-radius: 10px;
		background: var(--ask);
		color: var(--ask-text);
		font-weight: 600;
	}
</style>
