import type { DeletedEntry } from '#lib/entries.ts';
import { call, chosen, find, markPaid, remove, restore, today } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const params = event.url.searchParams;
	const choice = chosen(params);
	const deleted = Number(params.get('deleted'));
	const [list, gone] = await Promise.all([find(event, choice), deleted ? call<DeletedEntry[]>(event, 'GET', '/entries/deleted') : null]);
	return {
		...choice,
		list,
		today: today(),
		saved: Number(params.get('saved')) || null,
		restored: Number(params.get('restored')) || null,
		// Nothing to undo any more once it was restored.
		deleted: gone?.data.find((one) => one.id === deleted) ?? null
	};
};

export const actions: Actions = { paid: markPaid, remove, restore };
