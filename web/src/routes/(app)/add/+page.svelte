<script lang="ts">
	import { tick } from 'svelte';
	import { enhance } from '$app/forms';
	import { invalidateAll } from '$app/navigation';
	import CompanyForm from '#lib/components/CompanyForm.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Problem from '#lib/components/Problem.svelte';
	import { MAX_BYTES, problemText, type Waiting } from '#lib/documents.ts';
	import { formatAmount } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	let { data, form } = $props();

	type Sending = { key: number; name: string; problem: string | null };
	let sending = $state<Sending[]>([]);
	let over = $state(false);
	let key = 0;
	let queue: Promise<void> = Promise.resolve();
	let files = $state<HTMLInputElement>()!;
	let camera = $state<HTMLInputElement>()!;
	/** What the user is asked about: may this be removed? */
	let removing = $state<number | 'all' | null>(null);

	async function askToRemove(what: number | 'all') {
		removing = what;
		await tick();
		document.getElementById('remove-yes')?.focus();
	}

	async function keep() {
		const id = `remove-${removing}`;
		removing = null;
		await tick();
		document.getElementById(id)?.focus();
	}

	const working = (draft: Waiting) => ['waiting', 'reading', 'recognising'].includes(draft.state);
	const busy = $derived(data.drafts.some(working));

	$effect(() => {
		if (!busy) return;
		const timer = setInterval(() => invalidateAll(), 1500);
		return () => clearInterval(timer);
	});

	/** One file after the other. Each becomes its own document. */
	function add(list: FileList | null | undefined) {
		for (const file of list ?? []) {
			sending.push({ key: ++key, name: file.name, problem: null });
			const row = sending[sending.length - 1];
			queue = queue.then(() => send(file, row));
		}
	}

	async function send(file: File, row: Sending) {
		let problem = file.size > MAX_BYTES ? 'size' : null;
		if (!problem) {
			try {
				const answer = await fetch('/add/upload', {
					method: 'POST',
					headers: {
						'content-type': 'application/octet-stream',
						'x-file-name': encodeURIComponent(file.name.slice(0, 200).toWellFormed())
					},
					body: file
				});
				if (answer.redirected) return location.reload(); // signed out in the meantime
				problem = answer.ok ? null : answer.status === 413 ? 'size' : ((await answer.json()).problem ?? 'failed');
			} catch {
				problem = 'failed';
			}
		}
		if (problem) {
			row.problem = problemText(problem);
		} else {
			await invalidateAll();
			dismiss(row);
		}
	}

	function dismiss(row: Sending) {
		sending = sending.filter((other) => other.key !== row.key);
	}

	function picked(event: Event & { currentTarget: HTMLInputElement }) {
		add(event.currentTarget.files);
		event.currentTarget.value = '';
	}

	function drop(event: DragEvent) {
		event.preventDefault();
		over = false;
		add(event.dataTransfer?.files);
	}

	function about(draft: Waiting): string {
		if (draft.state === 'failed') return problemText(draft.problem ?? 'heavy');
		if (!draft.available) return t('add.gone');
		const euros = (draft.currency ?? 'EUR') === 'EUR' && draft.total !== null;
		const known = [draft.supplier, euros && formatAmount(draft.credit ? -draft.total! : draft.total!)].filter(Boolean).join(', ');
		return draft.source === 'xml' ? [known, t('add.peppol')].filter(Boolean).join('. ') : known;
	}
</script>

<svelte:head><title>{t('app.title', { page: t('add.title') })}</title></svelte:head>
<!-- A file dropped beside the drop zone would replace the page. -->
<svelte:window onkeydown={(e) => e.key === 'Escape' && removing !== null && keep()} ondragover={(e) => e.preventDefault()} ondrop={(e) => e.preventDefault()} />

{#snippet progress(state: 'sending' | 'waiting' | 'reading' | 'recognising')}
	<div class="progress">
		<progress aria-label={t(`add.states.${state}`)}></progress>
		<span class="muted">{t(`add.states.${state}`)}</span>
	</div>
{/snippet}

{#snippet confirmRemoval(ids: number[], text: string)}
	<form
		class="removal"
		method="POST"
		action="?/remove"
		aria-label={text}
		use:enhance={() => async ({ update }) => {
			removing = null;
			await update();
		}}
	>
		<p>{text}</p>
		{#each ids as id (id)}<input type="hidden" name="id" value={id} />{/each}
		<div class="choices">
			<button id="remove-yes" class="button quiet danger"><Icon name="bin" />{t('add.removeYes')}</button>
			<button type="button" class="button quiet" onclick={keep}>{t('add.removeNo')}</button>
		</div>
	</form>
{/snippet}

{#if !data.company}
	<div class="page company">
		<h1>{t('company.title')}</h1>
		<p class="muted">{t('company.intro')}</p>
		<CompanyForm action="?/company" company={null} {form} />
	</div>
{:else}
	<div class="columns">
		<div class="page">
			<h1>{t('add.title')}</h1>
			{#if data.notice}
				<p class="notice" role="status">
					{data.notice}
					{#if data.saved}<a href="/entries/{data.saved}">{t('add.seeEntry')}</a>{/if}
				</p>
			{/if}
			<div
				class={['drop', { over }]}
				role="group"
				aria-label={t('add.drop')}
				ondragover={() => (over = true)}
				ondragleave={() => (over = false)}
				ondrop={drop}
			>
				<svg viewBox="0 0 54 50" aria-hidden="true">
					<path class="arrow" d="M27 36V4M14 17 27 4l13 13" />
					<path class="tray" d="M3 31v16h48V31" />
				</svg>
				<h2>{t('add.drop')}</h2>
				<p class="muted">{t('add.types')}</p>
				<button type="button" class="button" onclick={() => files.click()}>{t('add.choose')}</button>
			</div>
			<p class="by-hand">{t('add.noDocument')} <a href="/entries/new">{t('add.byHand')}</a></p>
			<div class="phone">
				<button type="button" class="photo" onclick={() => camera.click()}>
					<svg viewBox="0 0 46 40" aria-hidden="true">
						<path d="M2 9h10l4-7h14l4 7h10v29H2z" /><circle cx="23" cy="22" r="8" />
					</svg>
					{t('add.photograph')}
				</button>
				<div class="two">
					<button type="button" class="button quiet" onclick={() => files.click()}>{t('add.chooseOne')}</button>
					<a class="button quiet" href="/entries/new">{t('add.byHandShort')}</a>
				</div>
			</div>
			<input
				bind:this={files}
				id="files"
				type="file"
				multiple
				hidden
				onchange={picked}
				accept=".pdf,.xml,.jpg,.jpeg,.png,application/pdf,application/xml,text/xml,image/jpeg,image/png"
			/>
			<input bind:this={camera} id="camera" type="file" hidden onchange={picked} accept="image/*" capture="environment" />
		</div>
		<div class="page waiting">
			<div class="heading">
				<h2>{t('add.waiting')}</h2>
				{#if data.drafts.length > 1 && removing !== 'all'}
					<button type="button" id="remove-all" class="link danger remove" onclick={() => askToRemove('all')}>{t('add.removeAll')}</button>
				{/if}
			</div>
			{#if data.drafts.length > 1 && removing === 'all'}
				{@render confirmRemoval(data.drafts.map((draft) => draft.id), t('add.removeAllAsk', { count: data.drafts.length }))}
			{/if}
			<Problem text={form && !form.field ? form.problem : null} />
			{#if !data.drafts.length && !sending.length}<p class="muted">{t('add.empty')}</p>{/if}
			<ul aria-live="polite">
				{#each sending as row (row.key)}
					<li>
						<div class="about">
							<h3>{row.name}</h3>
							{#if row.problem}<p class="bad"><Icon name="alert" />{row.problem}</p>{/if}
						</div>
						{#if row.problem}
							<button type="button" class="button quiet" onclick={() => dismiss(row)}>{t('add.dismiss')}</button>
						{:else}
							{@render progress('sending')}
						{/if}
					</li>
				{/each}
				{#each data.drafts as draft (draft.id)}
					<li>
						<div class="about">
							<h3>{draft.name}</h3>
							{#if !working(draft)}<p class="muted">{about(draft)}</p>{/if}
							{#if draft.same_file}
								<p>
									{t('add.sameFile')}
									{#if draft.same_file.kind === 'entry'}<a href="/entries/{draft.same_file.id}">{t('add.seeEntry')}</a>{/if}
								</p>
							{/if}
						</div>
						{#if draft.state === 'waiting' || draft.state === 'reading' || draft.state === 'recognising'}
							{@render progress(draft.state)}
						{:else}
							{const needs = $derived(draft.questions || draft.state === 'failed')}
							<a class={['state', { needs }]} href="/add/{draft.id}">
								<Icon name={needs ? 'clock' : 'check'} />
								{draft.state === 'failed'
									? t('add.complete')
									: draft.questions
										? t('add.toConfirm', { count: draft.questions })
										: t('add.ready')}
								<span class="visually-hidden">{draft.name}</span>
							</a>
						{/if}
						{#if removing === draft.id}
							{@render confirmRemoval([draft.id], t('add.removeAsk'))}
						{:else}
							<button type="button" id="remove-{draft.id}" class="link danger remove" onclick={() => askToRemove(draft.id)}>
								{t('add.remove')}
								<span class="visually-hidden">{draft.name}</span>
							</button>
						{/if}
					</li>
				{/each}
			</ul>
			<section class="note">
				<h3>{t('add.privacy')}</h3>
				<p class="muted">{t('add.privacyHelp')}</p>
			</section>
		</div>
	</div>
{/if}

<style>
	.company {
		max-width: 480px;
	}

	.columns {
		display: grid;
		grid-template-columns: 6fr 5fr;
		gap: 56px;
	}

	.columns > * {
		min-width: 0;
		align-content: start;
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

	.over {
		border-color: var(--action);
		background: var(--track);
	}

	.drop h2 {
		font-size: 1.6rem;
	}

	.drop p {
		max-width: 19rem;
	}

	.drop svg {
		width: 54px;
		fill: none;
		stroke-width: 5;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	.arrow {
		stroke: var(--accent);
	}

	.tray {
		stroke: var(--text);
	}

	.phone {
		display: none;
	}

	.by-hand a {
		font-weight: 700;
	}

	.two {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 10px;
	}

	.two .button {
		min-height: 52px;
		padding-inline: 0.5rem;
	}

	.heading {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 1rem;
		min-height: 44px;
	}

	.remove {
		min-height: 44px;
	}

	.removal .button {
		gap: 0.4rem;
		--size: 20px;
	}

	/* An icon and words. It opens the document. */
	.state {
		display: inline-flex;
		align-items: center;
		gap: 0.45rem;
		min-height: 44px;
		color: var(--text-muted);
		font-weight: 700;
		text-underline-offset: 3px;
		--size: 18px;
	}

	.state.needs {
		color: var(--accent-text);
	}

	.bad {
		display: flex;
		gap: 0.45rem;
		color: var(--out-text);
		--size: 20px;
	}

	.removal {
		display: flex;
		flex: 1 1 100%;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.7rem 1.25rem;
		padding: 0.9rem 1.1rem;
		border-radius: 12px;
		background: var(--panel);
	}

	.removal p {
		font-weight: 700;
	}

	ul {
		list-style: none;
	}

	li {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.6rem 1.25rem;
		padding-block: 17px;
		border-bottom: 1px solid var(--line);
	}

	li:first-child {
		padding-top: 0;
	}

	.about {
		flex: 1 1 14rem;
		min-width: 0;
		overflow-wrap: anywhere;
	}

	.choices {
		display: flex;
		flex-wrap: wrap;
		gap: 0.6rem;
	}

	.progress {
		display: grid;
		gap: 4px;
		width: 150px;
		font-size: 0.9rem;
	}

	progress {
		width: 100%;
		height: 8px;
		accent-color: var(--action);
	}

	.note {
		display: grid;
		gap: 0.3rem;
		margin-top: 0.5rem;
		padding: 1.25rem 1.4rem;
		border-radius: 16px;
		background: var(--panel);
	}

	h3 {
		margin: 0;
		font-size: 1.06rem;
	}

	@media (max-width: 959px) {
		.columns {
			gap: 32px;
		}
	}

	@media (max-width: 719px) {
		.columns {
			grid-template-columns: minmax(0, 1fr);
			gap: 28px;
		}

		.drop,
		.by-hand {
			display: none;
		}

		.phone {
			display: grid;
			gap: 18px;
		}

		.photo {
			display: grid;
			place-content: center;
			justify-items: center;
			gap: 18px;
			min-height: 190px;
			border: 1px solid var(--line-strong);
			border-radius: 18px;
			background: var(--panel);
			color: var(--text);
			font-size: 1.4rem;
			font-weight: 700;
			cursor: pointer;
		}

		.photo svg {
			width: 46px;
			fill: none;
			stroke: var(--accent);
			stroke-width: 4;
			stroke-linejoin: miter;
		}

		.about {
			flex-basis: 100%;
		}
	}
</style>
