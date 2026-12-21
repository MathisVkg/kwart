import { error, redirect } from '@sveltejs/kit';
import { api } from '#lib/server/api.ts';
import { saveTheme, sessionToken } from '#lib/server/cookies.ts';
import { isTheme } from '#lib/theme.ts';
import type { RequestHandler } from './$types.ts';

export const POST: RequestHandler = async (event) => {
	const form = await event.request.formData();
	const theme = form.get('theme');
	if (!isTheme(theme)) error(400);
	saveTheme(event.cookies, theme);
	if (event.locals.user) await api(event, 'PUT', '/me/theme', { token: sessionToken(event.cookies), body: { theme } });
	// Only the path is used, so this can't send anyone to another site.
	const back = URL.parse(String(form.get('back') ?? '/'), event.url.origin);
	redirect(303, back?.origin === event.url.origin ? back.pathname.replace(/^\/+/, '/') : '/');
};
