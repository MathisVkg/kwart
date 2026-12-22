<script lang="ts">
	import { page } from '$app/state';
	import Icon from '#lib/components/Icon.svelte';
	import Logo from '#lib/components/Logo.svelte';
	import ThemeSwitch from '#lib/components/ThemeSwitch.svelte';
	import { t } from '#lib/i18n/index.ts';
	import { vatAddress } from '#lib/vat.ts';

	let { data, children } = $props();
	let menu = $state<HTMLElement>()!;

	/** Leaving the menu with the keyboard closes it, as a click beside it does. */
	function left({ relatedTarget }: FocusEvent) {
		if (relatedTarget && !menu.contains(relatedTarget as Node)) menu.hidePopover();
	}

	const current = (path: string) => {
		const here = path === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(path);
		return here ? 'page' : undefined;
	};

	/** VAT opens on the quarter that the overview shows. */
	const to = (path: string) => (path === '/vat' && page.url.pathname === '/' ? vatAddress(page.url.searchParams.get('quarter')) : path);

	// On a phone, a review fills the screen.
	const review = $derived(page.route.id === '/(app)/add/[id]');

	const desktop = [
		{ path: '/', label: t('nav.overview') },
		{ path: '/entries', label: t('nav.entries') },
		{ path: '/vat', label: t('nav.vat') },
		{ path: '/recurring', label: t('nav.recurring') }
	];
	const phone = [
		{ path: '/', label: t('nav.overview'), icon: 'overview' },
		{ path: '/entries', label: t('nav.entries'), icon: 'entries' },
		{ path: '/add', label: t('nav.add'), icon: 'add' },
		{ path: '/vat', label: t('nav.vat'), icon: 'vat' }
	] as const;
</script>

<a class="skip button quiet" href="#content">{t('nav.skip')}</a>

<header class={{ review }}>
	<div class="inside">
	<a class="home" href="/" aria-label={t('nav.home')}><Logo /></a>
	<nav class="tabs" aria-label={t('nav.main')}>
		{#each desktop as { path, label } (path)}
			<a href={to(path)} data-label={label} aria-current={current(path)}>{label}</a>
		{/each}
	</nav>
	<div class="actions">
		<!-- On a phone, the theme and signing out are on the settings page. -->
		<a class="settings" href="/settings" aria-current={current('/settings')}>{t('nav.settings')}</a>
		<a class="button add" href="/add" aria-current={current('/add')}>{t('nav.addDocument')}</a>
		<button type="button" class="account" popovertarget="account" aria-label={t('nav.account')}>{data.initial}</button>
		<!-- A popover: the browser closes it with Escape or a click beside it, and gives the focus back. -->
		<div id="account" class="menu" popover bind:this={menu} onfocusout={left}>
			<a href="/settings" aria-current={current('/settings')} onclick={() => menu.hidePopover()}>{t('nav.settings')}</a>
			<ThemeSwitch />
			<form method="POST" action="/sign-out"><button class="link">{t('nav.signOut')}</button></form>
		</div>
	</div>
	</div>
</header>

{#if data.warnings.length}
	<aside class="warning" aria-label={t('backups.title')}>
		<div>
			<p class="label"><Icon name="alert" />{t('backups.title')}</p>
			{#each data.warnings as warning (warning)}<p>{t(`backupWarnings.${warning}`)}</p>{/each}
			<a href="/settings/backups">{t('backupWarnings.look')}</a>
		</div>
	</aside>
{/if}

<main id="content" class={{ review }} tabindex="-1">{@render children()}</main>

<nav class={["bar", { review }]} aria-label={t('nav.main')}>
	{#each phone as { path, label, icon } (path)}
		<a href={to(path)} aria-current={current(path)}><Icon name={icon} />{label}</a>
	{/each}
</nav>

<style>
	/* The band is as wide as the window, what is in it as wide as the page. */
	header {
		position: sticky;
		top: 0;
		z-index: 3;
		border-bottom: 1px solid var(--line);
		background: var(--panel);
	}

	.inside,
	main {
		width: 100%;
		max-width: 1680px; /* 1600 for the content */
		margin: 0 auto;
		padding-inline: 40px;
	}

	.inside {
		display: flex;
		align-items: center;
		height: calc(var(--header) - 1px);
	}

	.warning {
		width: 100%;
		max-width: 1680px;
		margin: 0 auto;
		padding: 24px 40px 0;
	}

	.warning div {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 1.2rem;
		padding: 0.85rem 1.1rem;
		border-radius: 12px;
		background: var(--panel);
	}

	.warning a {
		font-weight: 700;
	}

	/* The space below the header, for every page. */
	main {
		padding-block: 48px 60px;
	}

	main:focus {
		outline: none;
	}

	.home {
		display: flex;
		margin-right: 24px;
		text-decoration: none;
	}

	.tabs {
		display: flex;
		gap: 4px;
	}

	.tabs a {
		display: grid;
		align-content: center;
		justify-items: center;
		min-height: 44px;
		padding: 0 14px;
		border-radius: 10px;
		color: var(--text-muted);
		text-decoration: none;
	}

	/* Room for the bold text, so becoming bold moves nothing. */
	.tabs a::after {
		content: attr(data-label);
		height: 0;
		overflow: hidden;
		font-weight: 700;
		visibility: hidden;
	}

	:is(.tabs, .bar) a:hover {
		background: var(--track);
		color: var(--text);
	}

	.tabs a[aria-current] {
		background: var(--track);
		color: var(--text);
		font-weight: 700;
	}

	.actions {
		display: flex;
		align-items: center;
		gap: 24px;
		margin-left: auto;
		white-space: nowrap;
	}

	.account {
		display: grid;
		place-items: center;
		width: 46px;
		height: 46px;
		padding: 0;
		border: 1px solid var(--line-strong);
		border-radius: 50%;
		background: var(--track);
		font-weight: 700;
		cursor: pointer;
	}

	.account:focus-visible {
		border-radius: 50%;
	}

	.menu {
		position: fixed;
		inset: calc(var(--header) + 8px) max(40px, calc(50% - 800px)) auto auto;
		min-width: 190px;
		margin: 0;
		padding: 8px;
		border: 1px solid var(--line-strong);
		border-radius: 14px;
		background: var(--panel);
		color: var(--text);
	}

	.menu > a,
	.menu :global(button) {
		display: block;
		width: 100%;
		min-height: 44px;
		padding: 0.65rem 0.9rem;
		border-radius: 8px;
		color: var(--text);
		text-align: left;
		text-decoration: none;
		white-space: nowrap;
	}

	.menu :is(a, :global(button)):hover,
	.menu a[aria-current] {
		background: var(--track);
	}

	.menu :is(a, :global(button)):focus-visible {
		outline-offset: -3px;
	}

	.settings {
		display: none;
		padding-block: 0.65rem;
		color: var(--text-muted);
		text-decoration: none;
	}

	.settings[aria-current] {
		color: var(--text);
		font-weight: 700;
	}

	.bar {
		display: none;
	}

	.skip {
		position: fixed;
		top: 20px;
		left: 40px;
		z-index: 4;
		background: var(--panel);
	}

	.skip:not(:focus) {
		clip-path: inset(50%);
	}

	@media (max-width: 959px) {
		.inside,
		.warning,
		main {
			padding-inline: 20px;
		}

		.home {
			margin-right: 8px;
		}

		.tabs {
			gap: 0;
		}

		.tabs a {
			padding: 0 9px;
		}

		.actions {
			gap: 14px;
		}

		.menu {
			right: 20px;
		}

		.add {
			padding-inline: 0.8rem;
		}
	}

	@media (max-width: 719px) {
		.tabs,
		.add,
		.account {
			display: none;
		}

		.settings {
			display: block;
		}

		main {
			padding-block: 32px 120px;
		}

		main.review {
			padding-block: 14px 30px;
		}

		.skip {
			left: 20px;
		}

		.bar {
			position: fixed;
			z-index: 3;
			inset: auto 20px max(20px, env(safe-area-inset-bottom));
			display: grid;
			grid-template-columns: repeat(4, 1fr);
			gap: 4px;
			padding: 6px;
			border-radius: 18px;
			background: var(--panel);
		}

		.bar a {
			display: grid;
			justify-items: center;
			align-content: center;
			gap: 5px;
			min-height: 64px;
			border-radius: 12px;
			color: var(--text-muted);
			font-size: 0.82rem;
			text-decoration: none;
		}

		.bar a[aria-current] {
			background: var(--track);
			color: var(--text);
			font-weight: 700;
			--icon: var(--accent-text);
		}

		header.review,
		.bar.review {
			display: none;
		}
	}
</style>
