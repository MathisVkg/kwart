import type { LayoutServerLoad } from './$types.ts';

/** The letter on the account button. */
export const load: LayoutServerLoad = ({ locals }) => ({ initial: (locals.user?.email.trim()[0] ?? '').toUpperCase() });
