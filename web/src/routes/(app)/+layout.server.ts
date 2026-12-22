import type { LayoutServerLoad } from './$types.ts';

/** The letter on the account button, and what is wrong with the backups. The address is read so that every new page asks again. */
export const load: LayoutServerLoad = ({ locals, url }) => ({
	here: url.pathname,
	initial: (locals.user?.email.trim()[0] ?? '').toUpperCase(),
	startDate: locals.user?.start_date ?? null,
	warnings: locals.user?.backup_warnings ?? []
});
