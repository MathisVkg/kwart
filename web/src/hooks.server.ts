import { redirect } from '@sveltejs/kit';
import type { Handle } from '@sveltejs/kit/hooks';
import { api } from '#lib/server/api.ts';
import { colour } from '#lib/server/colours.ts';
import { savedTheme, saveTheme, sessionToken } from '#lib/server/cookies.ts';
import { language } from '#lib/i18n/index.ts';
import type { Theme } from '#lib/theme.ts';

const SMALL = 512 * 1024;
const UPLOAD = '/(app)/add/upload';

const HEADERS: Record<string, string> = {
	'x-content-type-options': 'nosniff',
	'x-frame-options': 'DENY',
	'referrer-policy': 'same-origin',
	'cross-origin-opener-policy': 'same-origin',
	'cross-origin-resource-policy': 'same-origin',
	'permissions-policy': 'geolocation=(), microphone=(), payment=(), usb=()',
	'cache-control': 'no-store'
};

export const handle: Handle = async ({ event, resolve }) => {
	const { request, url, cookies, locals, route } = event;

	// Another site can't act here with the user's cookies, whatever the type of request.
	if (request.method !== 'GET' && request.method !== 'HEAD') {
		const site = request.headers.get('sec-fetch-site');
		if (request.headers.get('origin') !== url.origin || (site && site !== 'same-origin')) {
			return new Response(null, { status: 403 });
		}
		// Only a document may be large. A body that doesn't say its size isn't sent by any browser.
		const size = request.headers.get('content-length');
		if (request.headers.has('transfer-encoding') && size === null) return new Response(null, { status: 411 });
		if (route.id !== UPLOAD && Number(size) > SMALL) return new Response(null, { status: 413 });
	}

	locals.user = null;
	locals.theme = savedTheme(cookies);
	const token = sessionToken(cookies);
	if (token && route.id !== '/health') {
		const me = await api<NonNullable<App.Locals['user']>>(event, 'GET', '/me', { token });
		if (me.ok) {
			locals.user = me.data;
			if (locals.theme !== me.data.theme) saveTheme(cookies, me.data.theme);
			locals.theme = me.data.theme;
		}
	}
	if (route.id?.startsWith('/(app)') && !locals.user) redirect(303, '/sign-in');

	// What a phone shows above the page has the colour of what is at the top of it.
	const bar = colour(locals.theme, route.id?.startsWith('/(app)') ? 'panel' : 'bg');
	const response = await resolve(event, {
		transformPageChunk: ({ html }) => html.replace('%kwart.lang%', language).replace('%kwart.theme%', locals.theme).replace('%kwart.bar%', bar),
		preload: ({ type, path }) => type === 'js' || type === 'css' || (type === 'font' && path.includes('archivo-latin-standard'))
	});
	for (const [name, value] of Object.entries(HEADERS)) response.headers.set(name, value);
	if (url.protocol === 'https:') response.headers.set('strict-transport-security', 'max-age=31536000');
	return response;
};
