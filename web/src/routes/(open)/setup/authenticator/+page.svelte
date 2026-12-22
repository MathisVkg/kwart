<script lang="ts">
	import Field from '#lib/components/Field.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();

	const codes = $derived(form && 'recoveryCodes' in form ? form.recoveryCodes : null);
	const problem = $derived(form && 'problem' in form ? form.problem : null);
	const qr = $derived(data.authenticator?.qr ?? []);
	const cells = $derived(
		qr.flatMap((row, y) => [...row].map((on, x) => (on === '1' ? `M${x} ${y}h1v1h-1z` : ''))).join('')
	);
	const secret = $derived(data.authenticator?.secret.match(/.{1,4}/g)?.join(' '));
	const title = $derived(codes ? t('recovery.title') : t('authenticator.title'));
</script>

<svelte:head><title>{t('app.title', { page: title })}</title></svelte:head>

{#if codes}
	<div class="steps">
		<h1>{title}</h1>
		<p class="muted">{t('recovery.intro')}</p>
		<ul aria-label={t('recovery.list')}>
			{#each codes as code (code)}<li>{code}</li>{/each}
		</ul>
		<a class="button" href="/" data-sveltekit-reload>{t('recovery.done')}</a>
	</div>
{:else}
	<form method="POST" class="steps">
		<h1>{title}</h1>
		<Problem text={problem} />
		<p>{t('authenticator.scan')}</p>
		<svg role="img" aria-label={t('authenticator.qr')} viewBox="-4 -4 {qr.length + 8} {qr.length + 8}" shape-rendering="crispEdges">
			<path d={cells} />
		</svg>
		<p class="muted">{t('authenticator.manual')} <strong>{secret}</strong></p>
		<Field
			name="code"
			label={t('authenticator.code')}
			autocomplete="one-time-code"
			inputmode="numeric"
			maxlength={7}
			problem={problem ? 'problem' : undefined}
		/>
		<button class="button">{t('authenticator.submit')}</button>
	</form>
{/if}

<style>
	svg {
		width: 220px;
		border-radius: 10px;
		background: var(--text);
		fill: var(--bg);
	}

	/* A QR code is dark on light in both themes: some apps can't read the opposite. */
	:global([data-theme='light']) svg {
		background: var(--bg);
		fill: var(--text);
	}

	strong {
		display: block;
		color: var(--text);
		user-select: all;
	}

	ul {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 0.75rem 1.5rem;
		padding: 1.25rem;
		border-radius: 14px;
		background: var(--panel);
		font-size: 1.06rem;
		font-weight: 700;
		letter-spacing: 0.02em;
		list-style: none;
	}
</style>
