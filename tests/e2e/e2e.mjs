// The whole path in a real browser (Edge, already on this PC and on GitHub): setup, documents, sign-out,
// failed sign-in, code, recovery code, themes, phone, keyboard, security headers. Needs a fresh stack: see run.sh.
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import { text } from 'node:stream/consumers';
import { chromium } from 'playwright-core';
import { documents } from './documents.mjs';
import { entries } from './entries.mjs';
import { https } from './https.mjs';
import { look } from './look.mjs';
import { overview, reminders } from './overview.mjs';
import { settings } from './settings.mjs';
import { direction, vat } from './vat.mjs';

// BASE is the address in the browser, HERE where it really is: a browser treats localhost more kindly than other addresses.
const HERE = process.env.HERE ?? `http://localhost:${process.env.KWART_PORT ?? 3100}`;
const parts = (process.env.PARTS ?? 'pages,documents,entries,settings,overview,reminders,vat,direction').split(',');
const BASE = process.env.KWART_URL ?? HERE, SECURE = BASE.startsWith('https:'), COOKIE = SECURE ? '__Host-kwart' : 'kwart';
const EMAIL = 'someone@example.test', PASSWORD = 'four invented words here';
const samples = JSON.parse(await text(process.stdin));
const shots = new URL('../../local/shots/', import.meta.url).pathname.replace(/^\/(\w:)/, '$1');
mkdirSync(shots, { recursive: true });
const done = (text) => console.log('ok  ', text);

const base32 = (s) => Buffer.from([...s].map((c) => 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(c).toString(2).padStart(5, '0')).join('').match(/.{8}/g).map((b) => parseInt(b, 2)));
const totp = (secret, shift = 0) => {
	const step = Buffer.alloc(8); step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + shift));
	const h = createHmac('sha1', base32(secret)).update(step).digest(); const o = h[19] & 15;
	return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0');
};

const browser = await chromium.launch({ channel: 'msedge', args: [`--host-resolver-rules=MAP ${new URL(BASE).hostname} 127.0.0.1`, ...(process.env.CERTIFICATE ? [`--ignore-certificate-errors-spki-list=${process.env.CERTIFICATE}`] : [])] });
const context = await browser.newContext({ viewport: { width: 1280, height: 770 } });
const page = await context.newPage();
page.setDefaultTimeout(8000);
const complaints = [];
const expected = /Failed to load resource: the server responded with a status of (401|404|409|413|422|429)|Cross-Origin-Opener-Policy header has been ignored/;   // the second: only over plain HTTP
page.on('console', (m) => ['error', 'warning'].includes(m.type()) && !expected.test(m.text()) && complaints.push(m.text().slice(0, 300)));
page.on('pageerror', (e) => complaints.push(String(e)));
const outside = [];
page.on('request', (r) => !r.url().startsWith(BASE) && !r.url().startsWith('data:') && outside.push(r.url()));

const shot = (name) => page.screenshot({ path: shot.path(name) });
shot.path = (name) => `${shots}${name}.png`;
const theme = () => page.locator('html').getAttribute('data-theme');
const at = async (path) => { await page.waitForURL(BASE + path); };
const fill = async (values) => { for (const [name, value] of Object.entries(values)) await page.fill(`#${name}`, value); };
const submit = () => page.click('form.steps .button');
const password = async (word = PASSWORD, email = EMAIL) => { await page.goto(`${BASE}/sign-in`); await fill({ email, password: word }); await submit(); };
const menu = () => page.click('.account');
const signOut = async () => { await menu(); await page.click('.menu form[action="/sign-out"] button'); await at('/sign-in'); };
const fits = async (name) => {
	assert.deepEqual([...new Set(await page.evaluate(look))], [], name);
};

/** The screen as it is now, in both themes and at every size, without leaving it. */
const both = async (name) => {
	const before = [page.viewportSize(), await theme()];
	for (const now of ['dark', 'light']) for (const [width, height, size] of [[1600, 900, 'wide'], [1280, 770, 'desktop'], [390, 844, 'phone']]) {
		await page.setViewportSize({ width, height }); await page.evaluate((one) => { document.documentElement.dataset.theme = one; }, now);
		await page.waitForTimeout(50); await fits(`${name} ${now} ${size}`); await shot(`${name}-${now}-${size}`);
	}
	await page.setViewportSize(before[0]); await page.evaluate((one) => { document.documentElement.dataset.theme = one; }, before[1]);
};

try {
	// Setup
	await page.goto(BASE); await at('/setup');
	assert.equal(await theme(), 'dark'); await both('setup');
	await fill({ email: EMAIL, password: PASSWORD, repeat: 'something else entirely' }); await submit();
	assert.match(await page.textContent('[role=alert]'), /different/);
	await fill({ password: PASSWORD, repeat: PASSWORD }); await submit(); await at('/setup/authenticator');
	const secret = (await page.textContent('strong')).replace(/\s/g, '');
	await both('authenticator');
	await fill({ code: '000000' }); await submit();
	assert.match(await page.textContent('[role=alert]'), /isn't right/);
	await page.goto(`${BASE}/setup/authenticator`);
	const used = totp(secret, -1);
	await fill({ code: used }); await submit(); await page.waitForSelector('ul li');
	const recovery = await page.locator('ul li').allTextContents();
	assert.equal(recovery.length, 10); await both('recovery');
	await page.click('a.button'); await at('/');
	await page.getByRole('heading', { name: 'No entries yet' }).waitFor();
	done('setup: account, authenticator, 10 recovery codes, overview');
	assert.equal((await page.goto(`${BASE}/setup`)).status(), 404);
	done('setup has disappeared');
	// The first backup follows by itself. Until it is on the NAS, every page says so.
	for (let i = 0; ; i++) {
		await page.goto(BASE); await page.waitForLoadState('networkidle');
		if (!await page.locator('.warning').count()) break;
		assert.match(await page.textContent('.warning'), /There is no copy of your data on the NAS yet/);
		assert.ok(i < 40, 'the first backup never arrived'); await page.waitForTimeout(500);
	}
	done('the first backup is made and copied by itself');

	// Cookies and headers
	const cookies = await context.cookies();
	const session = cookies.find((c) => c.name === COOKIE);
	assert.deepEqual([session.secure, session.httpOnly, session.sameSite], [SECURE, true, 'Strict']);
	assert.ok(Math.abs(session.expires - Date.now() / 1000 - 12 * 3600) < 60);
	const headers = (await page.goto(BASE)).headers();
	assert.match(headers['content-security-policy'], /default-src 'none'.*frame-ancestors 'none'/);
	assert.doesNotMatch(headers['content-security-policy'], /unsafe-(inline|eval)|\*/);
	assert.deepEqual([headers['x-frame-options'], headers['referrer-policy'], headers['cache-control']], ['DENY', 'same-origin', 'no-store']);
	assert.match(headers['strict-transport-security'] ?? 'none', SECURE ? /^max-age=\d{8,}$/ : /^none$/);   // for this name only
	done('cookie and security headers');
	for (const origin of ['http://evil.example', BASE.replace(/^https?:/, SECURE ? 'http:' : 'https:'), BASE.replace(/\d+$/, '9999'), 'null', undefined]) {
		for (const path of ['/theme', '/sign-out', '/sign-in']) {
			const answer = await fetch(HERE + path, { method: 'POST', redirect: 'manual', body: new URLSearchParams({ theme: 'light' }),
				headers: { cookie: `${COOKIE}=${session.value}`, ...(origin ? { origin } : {}) } });
			assert.equal(answer.status, 403, `${origin} ${path}`);
		}
	}
	await page.goto(BASE); await at('/'); assert.equal(await theme(), 'dark');
	done('forms from another site are refused');

	// Every page: sizes, themes, keyboard
	const pages = { overview: '/', entries: '/entries', new: '/entries/new', deleted: '/entries/deleted', add: '/add', vat: '/vat', recurring: '/recurring', settings: '/settings', categories: '/settings/categories', backups: '/settings/backups' };
	if (parts.includes('pages')) {
	for (const now of ['dark', 'light']) {
		if (now === 'light') { await page.goto(BASE); await menu(); await shot('menu-dark'); await page.click('.menu form[action="/theme"] button'); await page.waitForSelector('html[data-theme=light]'); await menu(); await shot('menu-light'); }
		for (const [width, height, size] of [[1600, 900, 'wide'], [1280, 770, 'desktop'], [390, 844, 'phone'], [760, 900, 'tablet'], [320, 640, 'small']]) {
			await page.setViewportSize({ width, height });
			for (const [name, path] of Object.entries(pages)) {
				await page.goto(BASE + path); await fits(`${name} ${size}`);
				assert.equal(await page.locator('h1').count(), 1);
				if (size === 'phone') assert.deepEqual([await page.locator('.account').isVisible(), await page.locator('.settings').isVisible()], [false, true]);
				// The same room between the header and what comes first, on every page
				const room = await page.evaluate(() => {
					const first = [...document.querySelectorAll('main *')].map((e) => e.getBoundingClientRect()).filter((r) => r.width > 2).map((r) => r.top);
					return Math.round(Math.min(...first) - document.querySelector('header').getBoundingClientRect().bottom);
				});
				assert.equal(room, width < 720 ? 32 : 48, `${name} ${size}: ${room} px under the header`);
				if (size === 'wide') assert.ok(await page.evaluate(() => document.querySelector('main').clientWidth) === 1600);
				if (size === 'wide' || size === 'desktop' || size === 'phone' || name === 'overview') await shot(`${name}-${now}-${size}`);
			}
		}
		await page.setViewportSize({ width: 1280, height: 770 });
	}
	done('10 pages at 1600, 1280, 760, 390 and 320 px in both themes, nothing scrolls sideways');
	const html = await (await fetch(HERE, { headers: { cookie: `${COOKIE}=${session.value}` } })).text();
	assert.match(html, /<html lang="en" data-theme="light">/);
	const bar = () => page.evaluate(() => [document.querySelector('meta[name=theme-color]').content, getComputedStyle(document.documentElement).getPropertyValue(document.querySelector('header') ? '--panel' : '--bg').trim()]);
	for (const path of ['/', '/entries']) { await page.goto(BASE + path); const [is, wanted] = await bar(); assert.equal(is, wanted); }   // the phone's status bar
	for (const [path, type] of [['/apple-touch-icon.png', 'image/png'], ['/icon.svg', 'image/svg+xml']]) { const icon = await fetch(HERE + path); assert.deepEqual([icon.status, icon.headers.get('content-type').split(';')[0]], [200, type]); }
	for (const path of ['/nothing-here', '/entries/999999', '/add/999999']) { await page.goto(BASE + path); await both(`error${path.replaceAll('/', '-')}`); }
	done('the theme is in the first HTML, so it never flashes; error pages in both themes');

	await page.goto(BASE);
	const seen = [];
	for (let i = 0; i < 12; i++) {
		await page.keyboard.press('Tab');
		const focus = await page.evaluate(() => { const e = document.activeElement, s = getComputedStyle(e); return e === document.body ? null : [e.textContent.trim() || e.getAttribute('aria-label'), s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2]; });
		if (!focus) break;
		assert.ok(focus[1], `no visible focus on ${focus[0]}`); seen.push(focus[0]);
		if (i === 0) await shot('focus-skip');
	}
	assert.deepEqual(seen.slice(0, 8), ['Skip to content', 'kwart', 'Overview', 'Entries', 'VAT', 'Recurring', 'Add a document', 'S']);
	await page.goto(BASE); for (let i = 0; i < 4; i++) await page.keyboard.press('Tab');
	await page.keyboard.press('Enter'); await at('/entries');
	done('keyboard: order, visible focus, Enter opens the page');

	// The account menu, with the keyboard only
	const here = () => page.evaluate(() => document.activeElement.textContent.trim());
	const shown = () => page.locator('.menu').isVisible();
	await page.goto(BASE); await page.waitForLoadState('networkidle');
	const account = page.getByRole('button', { name: 'Account: settings, theme and signing out' });
	await account.focus(); assert.equal(await shown(), false);
	await page.keyboard.press('Enter'); assert.equal(await shown(), true);
	for (const item of ['Settings', 'Dark theme', 'Sign out']) { await page.keyboard.press('Tab'); assert.equal(await here(), item); }
	await page.keyboard.press('Escape'); assert.deepEqual([await shown(), await here()], [false, 'S']);
	await page.keyboard.press('Space'); assert.equal(await shown(), true);
	await page.keyboard.press('Tab'); await page.keyboard.press('Shift+Tab'); await page.keyboard.press('Shift+Tab'); assert.equal(await shown(), false);
	await menu(); await page.mouse.click(600, 600); assert.equal(await shown(), false);
	await account.focus(); await page.keyboard.press('Enter'); await page.keyboard.press('Tab'); await page.keyboard.press('Enter'); await at('/settings');
	assert.equal(await shown(), false);
	done('the account menu works with the keyboard, and closes with Escape, on leaving it and on a click beside it');
	} else { await page.goto(`${BASE}/settings`); await page.click('main form[action="/theme"] button'); await page.waitForSelector('html[data-theme=light]'); }

	if (SECURE) await https({ here: HERE, base: BASE, done });
	if (parts.includes('documents')) await documents({ page, base: BASE, samples, shot, fits, done });
	if (parts.includes('settings')) await settings({ page, base: BASE, shot, fits, done });
	if (parts.includes('overview')) await overview({ page, base: BASE, shot, fits, done });
	if (parts.includes('reminders')) await reminders({ page, base: BASE, shot, fits, done });
	if (parts.includes('direction')) await direction({ page, base: BASE, samples, shot, fits, done });
	if (parts.includes('vat')) await vat({ page, base: BASE, shot, fits, done });
	if (parts.includes('entries')) await entries({ page, base: BASE, samples, shot, fits, done });

	// Signing out and in again
	await signOut();
	assert.equal(await theme(), 'light'); await both('sign-in');
	const old = await fetch(HERE, { redirect: 'manual', headers: { cookie: `${COOKIE}=${session.value}` } });
	assert.equal(old.headers.get('location'), '/sign-in');
	for (const path of Object.values(pages)) { await page.goto(BASE + path); await at('/sign-in'); }
	done('sign-out ends the session on the server too, and every page asks to sign in');

	await password('not the right password');
	const message = await page.textContent('[role=alert]');
	await password(PASSWORD, 'other@example.test');
	assert.equal(await page.textContent('[role=alert]'), message); await both('sign-in-wrong');
	done('failed sign-in: same message for a wrong email and a wrong password');
	await password(); await at('/sign-in/code'); await both('code');
	await fill({ code: used }); await submit();
	assert.match(await page.textContent('[role=alert]'), /already used/);
	await fill({ code: totp(secret) }); await submit(); await at('/');
	assert.equal(await theme(), 'light');
	done('sign-in with a code, a used code is refused, the theme is remembered');
	await menu(); await page.click('.menu form[action="/theme"] button'); await page.waitForSelector('html[data-theme=dark]');
	await signOut(); await shot('sign-in-dark');
	await password(); await at('/sign-in/code'); await page.click('text=Use a recovery code'); await page.waitForSelector('#code[autocomplete=off]');
	await fill({ code: recovery[0] }); await submit(); await at('/');
	done('sign-in with a recovery code');
	await signOut();
	await page.setViewportSize({ width: 390, height: 844 }); await page.goto(`${BASE}/sign-in`); await fits('sign-in'); await shot('sign-in-phone');
	await page.setViewportSize({ width: 1280, height: 770 });

	// Lockout
	for (let i = 0; i < 5; i++) await password('wrong wrong wrong');
	assert.match(await page.textContent('[role=alert]'), /Try again in 30 seconds/);
	await password();
	assert.match(await page.textContent('[role=alert]'), /Try again in \d+ seconds/); await shot('wait-dark');
	done('after 5 failures even the right password waits');

	assert.deepEqual([...new Set(complaints)], []); done('no console error, nothing refused by the security policy');
	assert.deepEqual(outside, []); done('no request to another site');
} catch (error) {
	console.log('FAILED at', page.url(), '\n', error.message); console.log('console:', [...new Set(complaints)]);
	await shot('failed'); process.exitCode = 1;
} finally { await browser.close(); }
