import { error, redirect } from '@sveltejs/kit';
import { address, kept, type Entry } from '#lib/entries.ts';
import { call, markPaid, numbered, today } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { ok, data } = await call<Entry>(event, 'GET', numbered(event.params.id));
	if (!ok) error(404);
	const choice = kept(event.url.searchParams);
	return {
		entry: data as Entry,
		today: today(),
		changed: event.url.searchParams.has('changed'),
		back: address(choice),
		edit: address(choice, {}, `/entries/${data.id}/edit`)
	};
};

export const actions: Actions = {
	paid: markPaid,
	remove: async (event) => {
		// The filters of the list come along in the form: an action has its own address.
		const choice = kept(new URLSearchParams(String((await event.request.formData()).get('list') ?? '')));
		const { ok } = await call(event, 'DELETE', numbered(event.params.id));
		redirect(303, address(choice, ok ? { deleted: event.params.id } : {}));
	}
};
