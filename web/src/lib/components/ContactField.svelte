<script lang="ts">
	import Control from '#lib/components/Control.svelte';
	import type { Contact } from '#lib/entries.ts';
	import type { EntryForm } from '#lib/entry-form.svelte.ts';
	import { fold } from '#lib/format.ts';
	import { t } from '#lib/i18n/index.ts';

	/** The name, with the known contacts that match while it is typed. Choosing one fills in the rest. */
	interface Props {
		form: EntryForm;
		contacts: Contact[];
		label: string;
		wrong: boolean;
		note?: string;
	}
	let { form, contacts, label, wrong, note }: Props = $props();

	let open = $state(false);
	let active = $state(-1);
	const typed = $derived(fold(form.name));
	const digits = $derived(form.name.replace(/[\s.]/g, '').toUpperCase());
	const matches = $derived(
		typed ? contacts.filter((one) => fold(one.name).includes(typed) || (digits.length > 3 && one.vat_number?.includes(digits))).slice(0, 6) : []
	);
	const shown = $derived(open && matches.length > 0);

	function choose(contact: Contact) {
		form.chooseContact(contact);
		open = false;
	}

	function pressed(event: KeyboardEvent) {
		if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			if (!matches.length) return;
			event.preventDefault();
			const step = event.key === 'ArrowDown' ? 1 : -1;
			active = open ? (active + step + matches.length + (active < 0 && step < 0 ? 1 : 0)) % matches.length : 0;
			open = true;
		} else if (event.key === 'Enter' && shown && active >= 0) {
			event.preventDefault();
			choose(matches[active]);
		} else if (event.key === 'Escape' && shown) {
			event.preventDefault();
			open = false;
		}
	}
</script>

<Control
	id="party_name"
	{label}
	{wrong}
	{note}
	bind:value={form.name}
	oninput={() => {
		open = true;
		active = -1;
	}}
	extra={{
		role: 'combobox',
		'aria-expanded': shown,
		'aria-controls': 'contacts',
		'aria-autocomplete': 'list',
		'aria-activedescendant': shown && active >= 0 ? `contact-${matches[active].id}` : undefined,
		onkeydown: pressed,
		onblur: () => (open = false)
	}}
>
	<ul id="contacts" role="listbox" aria-label={t('manual.contacts')} hidden={!shown}>
		{#each matches as contact, i (contact.id)}
			<!-- The keyboard stays in the text field, which follows the arrow keys. -->
			<!-- svelte-ignore a11y_click_events_have_key_events -->
			<li
				id="contact-{contact.id}"
				role="option"
				aria-selected={i === active}
				onpointerdown={(event) => event.preventDefault()}
				onclick={() => choose(contact)}
			>
				<strong>{contact.name}</strong>
				{#if contact.vat_number}<span class="muted">{contact.vat_number}</span>{/if}
			</li>
		{/each}
	</ul>
</Control>

<style>
	ul:not([hidden]) {
		position: absolute;
		inset: 100% 0 auto;
		z-index: 2;
		margin-top: 6px;
		padding: 6px;
		border: 1px solid var(--line-strong);
		border-radius: 12px;
		background: var(--panel);
		list-style: none;
	}

	li {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		gap: 0 1rem;
		padding: 0.6rem 0.75rem;
		border-radius: 8px;
		overflow-wrap: anywhere;
		cursor: pointer;
	}

	li:hover,
	li[aria-selected='true'] {
		background: var(--track);
	}
</style>
