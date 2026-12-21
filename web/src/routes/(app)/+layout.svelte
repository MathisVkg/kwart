<script lang="ts">
	import { page } from '$app/state';
	import Icon from '#lib/components/Icon.svelte';
	import Logo from '#lib/components/Logo.svelte';
	import ThemeSwitch from '#lib/components/ThemeSwitch.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { children } = $props();

	const current = (path: string) => {
		const here = path === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(path);
		return here ? 'page' : undefined;
	};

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

<header>
	<a class="home" href="/" aria-label={t('nav.home')}><Logo /></a>
	<nav class="tabs" aria-label={t('nav.main')}>
		{#each desktop as { path, label } (path)}
			<a href={path} aria-current={current(path)}>{label}</a>
		{/each}
	</nav>
	<div class="actions">
		<ThemeSwitch />
		<form method="POST" action="/sign-out"><button class="link">{t('nav.signOut')}</button></form>
		<a class="button add" href="/add" aria-current={current('/add')}>{t('nav.addDocument')}</a>
	</div>
</header>

<main id="content" tabindex="-1">{@render children()}</main>

<nav class="bar" aria-label={t('nav.main')}>
	{#each phone as { path, label, icon } (path)}
		<a href={path} aria-current={current(path)}><Icon name={icon} />{label}</a>
	{/each}
</nav>

<style>
	header,
	main {
		width: 100%;
		max-width: 1280px;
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
		padding-block: 14px 60px;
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
		.add {
			display: none;
		}

		main {
			padding-block: 14px 120px;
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
	}
</style>
