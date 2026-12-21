<script lang="ts">
	import { page } from '$app/state';
	import Icon from '#lib/components/Icon.svelte';
	import Logo from '#lib/components/Logo.svelte';
	import ThemeSwitch from '#lib/components/ThemeSwitch.svelte';
	import { t } from '#lib/i18n/index.ts';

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

<a class="skip button" href="#content">{t('nav.skip')}</a>

<header class={{ review }}>
	<a class="home" href="/" aria-label={t('nav.home')}><Logo /></a>
	<nav class="tabs" aria-label={t('nav.main')}>
		{#each desktop as { path, label } (path)}
			<a href={path} aria-current={current(path)}>{label}</a>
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
</header>

<main id="content" class={{ review }} tabindex="-1">{@render children()}</main>

<nav class={["bar", { review }]} aria-label={t('nav.main')}>
	{#each phone as { path, label, icon } (path)}
		<a href={path} aria-current={current(path)}><Icon name={icon} />{label}</a>
	{/each}
</nav>

<style>
	header,
	main {
		width: 100%;
		max-width: 1680px; /* 1600 for the content */
		margin: 0 auto;
		padding-inline: 40px;
	}

	header {
		display: flex;
		align-items: center;
		min-height: 86px;
		padding-block: 20px;
	}

	main {
		padding-block: 38px 60px;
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
		place-items: center;
		min-height: 44px;
		padding: 0 14px;
		border-radius: 10px;
		color: var(--text-muted);
		text-decoration: none;
	}

	.tabs a:hover {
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
		position: absolute;
		inset: 76px max(40px, calc(50% - 800px)) auto auto;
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
		position: absolute;
		top: 20px;
		left: 40px;
		z-index: 2;
	}

	.skip:not(:focus) {
		clip-path: inset(50%);
	}

	@media (max-width: 959px) {
		header,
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
		header {
			min-height: 0;
			padding-block: 14px 6px;
		}

		.tabs,
		.add,
		.account {
			display: none;
		}

		.settings {
			display: block;
		}

		main {
			padding-block: 26px 120px;
		}

		main.review {
			padding-block: 14px 30px;
		}

		.skip {
			left: 20px;
		}

		.bar {
			position: fixed;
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
			--icon: var(--out);
		}

		header.review,
		.bar.review {
			display: none;
		}
	}
</style>
