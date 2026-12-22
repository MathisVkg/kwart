<script lang="ts">
	import { t } from '#lib/i18n/index.ts';
	import { LOGO_BODY, LOGO_QUARTER, LOGO_VIEW } from '#lib/shapes.ts';
</script>

<span class="logo">
	<svg viewBox={LOGO_VIEW} aria-hidden="true">
		<path class="body" d={LOGO_BODY} />
		<path class="quarter" d={LOGO_QUARTER} />
	</svg>
	<span class="word">{t('app.logo')}</span>
</span>

<style>
	.logo {
		display: inline-flex;
		align-items: center;
		gap: 0.65rem;
		color: var(--text);
	}

	svg {
		width: 30px;
		height: 30px;
	}

	.body {
		fill: var(--text);
	}

	.quarter {
		fill: var(--accent);
	}

	.word {
		font-size: 1.4rem;
		font-weight: 800;
		font-stretch: 125%;
		line-height: 1;
		letter-spacing: -0.04em;
	}
</style>
