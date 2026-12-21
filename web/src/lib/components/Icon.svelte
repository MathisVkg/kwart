<script lang="ts">
	const shapes = {
		overview: 'M12 3a9 9 0 1 0 9 9h-9zM12 3a9 9 0 0 1 9 9',
		entries: 'M4 6h16M4 12h11M4 18h13',
		add: 'M12 4v16M4 12h16',
		vat: 'M19 5 5 19M7 4.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 1 0 0-5M17 14.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 1 0 0-5'
	};

	let { name }: { name: keyof typeof shapes } = $props();
</script>

<svg viewBox="0 0 24 24" aria-hidden="true"><path d={shapes[name]} /></svg>

<style>
	svg {
		width: 24px;
		height: 24px;
		fill: none;
		stroke: var(--icon, currentColor);
		stroke-width: 2.2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}
</style>
