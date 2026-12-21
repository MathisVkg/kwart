import type { Cookies } from '@sveltejs/kit';
import { isTheme, type Theme } from '#lib/theme.ts';

// Over plain HTTP (KWART_URL starts with http://), a browser refuses Secure cookies.
const secure = !process.env.ORIGIN?.startsWith('http://');
// `__Host-` makes the browser refuse the cookie unless it is Secure and belongs to this exact address.
const prefix = secure ? '__Host-' : '';
const SESSION = `${prefix}kwart`;
const STEP = `${prefix}kwart-step`;
const THEME = `${prefix}kwart-theme`;
const options = { path: '/', secure, httpOnly: true, sameSite: 'strict' } as const;

export const sessionToken = (cookies: Cookies) => cookies.get(SESSION);
/** The token between two steps: password then code, or account then authenticator. */
export const stepToken = (cookies: Cookies) => cookies.get(STEP);

export function startStep(cookies: Cookies, token: string) {
	cookies.set(STEP, token, { ...options, maxAge: 30 * 60 });
}

export function startSession(cookies: Cookies, token: string) {
	cookies.delete(STEP, options);
	cookies.set(SESSION, token, { ...options, maxAge: 12 * 60 * 60 });
}

export function endSession(cookies: Cookies) {
	cookies.delete(SESSION, options);
	cookies.delete(STEP, options);
}

/** The sign-in page has no user yet, so the last theme is also kept in a cookie. */
export function savedTheme(cookies: Cookies): Theme {
	const value = cookies.get(THEME);
	return isTheme(value) ? value : 'dark';
}

export function saveTheme(cookies: Cookies, theme: Theme) {
	cookies.set(THEME, theme, { ...options, maxAge: 365 * 24 * 60 * 60 });
}
