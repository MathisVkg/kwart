<script lang="ts">
	import { page } from '$app/state';
	import Logo from '#lib/components/Logo.svelte';
	import Ring from '#lib/components/Ring.svelte';
	import ThemeSwitch from '#lib/components/ThemeSwitch.svelte';
	import { language, languages, t } from '#lib/i18n/index.ts';

	let { children } = $props();

	// The recovery codes are shown once: leaving that page for another theme would lose them.
	const once = $derived(Boolean(page.form?.recoveryCodes));
</script>

<div class="split">
	<div class="side" aria-hidden="true">
		<div class="ring">
			<Ring band={14.4} gap={1.6} highlight={0} rest="track-rest"><span class="word">{t('app.logo')}</span></Ring>
		</div>
	</div>
	<main>
		<div class="column">
			<div class="logo"><Logo /></div>
			{@render children()}
			{#if !once}
				<div class="settings">
					<div class="language">
						<label for="language">{t('signIn.language')}</label>
						<select id="language" value={language}>
							{#each Object.entries(languages) as [key, { name }] (key)}
								<option value={key}>{name}</option>
							{/each}
						</select>
					</div>
					<ThemeSwitch underlined />
				</div>
			{/if}
		</div>
	</main>
</div>

<style>
	.split {
		display: grid;
		grid-template-columns: 52fr 48fr;
		min-height: 100dvh;
	}

	.side {
		display: grid;
		place-items: center;
		padding: 2.5rem;
		background: var(--panel);
	}

	.ring {
		width: min(100%, 76dvh);
	}

	.word {
		font-size: clamp(2.6rem, 6.8vw, 6.4rem);
		font-weight: 800;
		font-stretch: 125%;
		line-height: 1;
		letter-spacing: -0.06em;
	}

	main {
		display: grid;
		align-items: center;
		padding: 2.5rem clamp(1.25rem, 6vw, 4.8rem);
	}

	.column {
		width: 100%;
		max-width: 460px;
	}

	.logo {
		display: none;
		margin-bottom: 2.5rem;
	}

	.settings {
		display: flex;
		align-items: flex-end;
		justify-content: space-between;
		gap: 1rem;
		margin-top: 4rem;
	}

	.language {
		display: grid;
		width: 160px;
		border-bottom: 1px solid var(--line-strong);
	}

	label {
		color: var(--text-muted);
		font-size: 0.9rem;
	}

	select {
		min-height: 46px;
		margin-left: -4px;   /* the browser's own space before the text */
		border: 0;
		background: var(--bg);
		font-size: 1.06rem;
		font-weight: 700;
	}

	@media (max-width: 719px) {
		.split {
			grid-template-columns: 1fr;
		}

		.side {
			display: none;
		}

		main {
			align-items: start;
			padding-block: 1.25rem 2.5rem;
		}

		.logo {
			display: block;
		}
	}
</style>
