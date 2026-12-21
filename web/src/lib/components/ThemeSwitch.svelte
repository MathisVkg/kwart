<script lang="ts">
	import { page } from '$app/state';
	import { t } from '#lib/i18n/index.ts';
	import { otherTheme } from '#lib/theme.ts';

	let { underlined = false }: { underlined?: boolean } = $props();

	const next = $derived(otherTheme(page.data.theme));
</script>

<!-- A plain form: the server answers with the page already in the new theme. -->
<form method="POST" action="/theme">
	<input type="hidden" name="theme" value={next} />
	<input type="hidden" name="back" value={page.url.pathname} />
	<button class={["link", { underlined }]}>{t(`theme.${next}`)}</button>
</form>

<style>
	button {
		white-space: nowrap;
	}

	.underlined {
		text-decoration: underline;
		text-underline-offset: 2px;
	}
</style>
