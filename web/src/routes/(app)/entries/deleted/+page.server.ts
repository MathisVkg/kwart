import { address, kept, type DeletedEntry } from '#lib/entries.ts';
import { call, restore } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => ({
	entries: (await call<DeletedEntry[]>(event, 'GET', '/entries/deleted')).data as DeletedEntry[],
	back: address(kept(event.url.searchParams))
});

export const actions: Actions = { restore };
