import { error } from '@sveltejs/kit';
import type { Backups } from '#lib/backups.ts';
import { call } from '#lib/server/entries.ts';
import type { Actions, PageServerLoad } from './$types.ts';

export const load: PageServerLoad = async (event) => {
	const { ok, data } = await call<Backups>(event, 'GET', '/backups');
	if (!ok) error(503);
	return { backups: data as Backups };
};

export const actions: Actions = {
	default: async (event) => {
		await call(event, 'POST', '/backups');
	}
};
