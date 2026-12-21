<script lang="ts">
	import { t } from '#lib/i18n/index.ts';
</script>

<svelte:head><title>{t('app.title', { page: t('add.title') })}</title></svelte:head>

<div class="columns">
	<div class="page">
		<h1>{t('add.title')}</h1>
		<section class="drop">
			<svg viewBox="0 0 54 50" aria-hidden="true">
				<path class="arrow" d="M27 36V4M14 17 27 4l13 13" />
				<path class="tray" d="M3 31v16h48V31" />
			</svg>
			<h2>{t('add.notReady')}</h2>
			<p class="muted">{t('add.notReadyHelp')}</p>
		</section>
	</div>
	<div class="page waiting">
		<h2>{t('add.waiting')}</h2>
		<p class="muted">{t('add.empty')}</p>
		<section class="note">
			<h3>{t('add.privacy')}</h3>
			<p class="muted">{t('add.privacyHelp')}</p>
		</section>
	</div>
</div>

<style>
	.columns {
		display: grid;
		grid-template-columns: 6fr 5fr;
		gap: 56px;
	}

	.drop {
		display: grid;
		justify-items: center;
		align-content: center;
		gap: 0.9rem;
		min-height: 400px;
		padding: 2rem 1.25rem;
		border: 2px dashed var(--line-strong);
		border-radius: 18px;
		background: var(--panel);
		text-align: center;
	}

	.drop h2 {
		font-size: 1.6rem;
	}

	.drop p {
		max-width: 19rem;
	}

	svg {
		width: 54px;
		fill: none;
		stroke-width: 5;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	.arrow {
		stroke: var(--out);
	}

	.tray {
		stroke: var(--text);
	}

	.waiting {
		align-content: start;
		padding-top: 1rem;
	}

	.note {
		display: grid;
		gap: 0.3rem;
		padding: 1.25rem 1.4rem;
		border-radius: 16px;
		background: var(--panel);
	}

	h3 {
		margin: 0;
		font-size: 1.06rem;
	}

	@media (max-width: 719px) {
		.columns {
			grid-template-columns: 1fr;
			gap: 28px;
		}

		.drop {
			min-height: 240px;
		}

		.waiting {
			padding-top: 0;
		}
	}
</style>
