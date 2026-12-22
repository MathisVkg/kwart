import { error } from '@sveltejs/kit';
import { address, kept, type Entry } from '#lib/entries.ts';
import { openSections, vatAddress } from '#lib/vat.ts';
import { call, markPaid, numbered, remove, today } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { ok, data } = await call<Entry>(event, 'GET', numbered(event.params.id));
	if (!ok) error(404);
	const choice = kept(event.url.searchParams);
	return {
		entry: data as Entry,
		today: today(),
		changed: event.url.searchParams.has('changed'),
		back: choice.vat ? vatAddress(choice.vat, openSections(choice.open ?? null), choice.row ?? '') : address(choice),
		fromVat: !!choice.vat,
		edit: address(choice, {}, `/entries/${data.id}/edit`)
	};
};

export const actions: Actions = {
	paid: markPaid,
	remove
};
