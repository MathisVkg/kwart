// The backups and the categories in the settings, and the warning on every page. The NAS is a folder of the backup container.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';

const run = (...command) => execFileSync('docker', ['compose', 'exec', '-T', ...command], { encoding: 'utf8' });
const sql = (text) => run('db', 'psql', '-qAt', '-U', 'kwart', '-d', 'kwart', '-c', text).trim();
const MARKER = '/nas/backups/kwart-nas-marker.txt';

export async function settings({ page, base, shot, fits, done }) {
	const size = (width, height) => page.setViewportSize({ width, height });
	const theme = async (name) => {
		await page.goto(`${base}/settings`);
		if (await page.locator('html').getAttribute('data-theme') !== name) await page.click('main form[action="/theme"] button');
		await page.waitForSelector(`html[data-theme=${name}]`);
	};
	const go = async (path) => { await page.goto(base + path); await page.waitForLoadState('networkidle'); };
	const now = page.getByRole('button', { name: 'Back up now' });
	const backUp = async () => { await now.click(); await page.getByRole('button', { name: 'Backing up…' }).waitFor(); await now.waitFor({ timeout: 30_000 }); };
	const main = async () => (await page.innerText('main')).replace(/\s+/g, ' ');
	const everywhere = async (kind) => {
		for (const name of ['dark', 'light']) {
			await theme(name);
			for (const [width, height, wide] of [[1600, 900, 'wide'], [390, 844, 'phone'], [320, 640, 'small']]) {
				await size(width, height); await go('/settings/backups'); await fits(`backups ${kind} ${wide} ${name}`);
				if (wide !== 'small') await page.screenshot({ path: shot.path(`backups-${kind}-${name}-${wide}`), fullPage: true });
			}
		}
		await size(1280, 900);
	};

	// The NAS is there
	await size(1280, 900); await go('/settings');
	await page.getByRole('link', { name: 'Backups', exact: true }).click(); await page.waitForURL(/\/settings\/backups$/); await now.waitFor({ timeout: 30_000 });
	await backUp();
	assert.match(await main(), /Backup you asked for/); assert.match(await main(), /Last restore check Passed, \d/);
	assert.equal(await page.locator('.warning').count(), 0);
	const copies = run('backup', 'ls', '/nas/backups').split('\n').filter((name) => name.endsWith('.backup'));
	assert.ok(copies.length >= 2); assert.ok(!/partial/.test(run('backup', 'ls', '-A', '/nas/backups')));
	await everywhere('good');
	done('"Back up now" makes a copy here and on the NAS, and the check of the newest copy is shown');

	// The NAS is off, and nothing arrived yet
	run('backup', 'rm', MARKER); sql("DELETE FROM backup_runs");
	await go('/settings/backups'); await backUp();
	assert.match(await main(), /Good Not yet The NAS folder isn't there: .* Kwart tries again every hour\./);
	for (const path of ['/', '/entries', '/entries/new', '/add', '/vat', '/recurring', '/settings', '/settings/categories']) {
		await go(path); assert.match(await page.textContent('.warning'), /There is no copy of your data on the NAS yet/, path);
	}
	// Then three days without one, and a failed check
	sql("UPDATE backup_runs SET started_at = started_at - interval '3 days', finished_at = finished_at - interval '3 days', nas = 'done', problem = NULL");
	sql("INSERT INTO backup_runs (kind, reason, state, started_at, finished_at, problem) VALUES ('check', 'week', 'failed', now(), now(), 'damaged')");
	await go('/'); assert.match(await page.textContent('.warning'), /more than 48 hours old.*restore check failed/s);
	await shot('warning-dark'); await size(390, 844); await go('/entries'); await fits('warning on a phone'); await shot('warning-phone'); await size(1280, 900);
	await page.getByRole('link', { name: 'See the backups' }).click(); await page.waitForURL(/\/settings\/backups$/);
	assert.match(await main(), /Failed, .*The copy is damaged or incomplete\./);
	await everywhere('failed');
	done('without the NAS: never "good", and a warning on every page');

	// It comes back
	run('backup', 'touch', MARKER); await go('/settings/backups'); await backUp();
	await go('/'); assert.equal(await page.locator('.warning').count(), 0);
	done('the NAS is back: copied, checked, and the warning is gone');

	// Categories, with the keyboard only
	await go('/settings'); await page.getByRole('link', { name: 'Categories', exact: true }).click(); await page.waitForURL(/\/settings\/categories$/); await page.waitForLoadState('networkidle');
	const saved = sql('SELECT string_agg(deductible_bp::text, \',\' ORDER BY id) FROM entry_lines');
	const box = page.locator('#category-car_fuel'); const was = await box.inputValue();
	assert.equal(was, '50'); assert.match(await main(), /The answer of your accountant is the right one/);
	await box.focus(); assert.ok(await box.evaluate((e) => getComputedStyle(e).outlineStyle !== 'none' || getComputedStyle(e).borderBottomWidth !== '0px'));
	const type = async (text) => { await box.focus(); await page.keyboard.press('Control+A'); await page.keyboard.type(text); await page.keyboard.press('Enter'); };
	for (const wrong of ['101', '-1', 'half', '']) { await box.focus(); await page.keyboard.press('Control+A'); await page.keyboard.press('Delete'); await type(wrong); await page.getByText('Type a percentage from 0 to 100.').waitFor(); }
	assert.equal(await page.evaluate(() => document.activeElement.id), 'category-car_fuel'); await shot('categories-wrong');
	await type('35'); await page.getByText('Saved.', { exact: false }).first().waitFor(); await page.waitForURL(/\?saved/);
	assert.equal(await box.inputValue(), '35');
	await go('/entries/new'); await page.selectOption('#category', 'car_fuel'); assert.equal(await page.inputValue('#line-0-deductible'), '35');
	assert.equal(sql('SELECT string_agg(deductible_bp::text, \',\' ORDER BY id) FROM entry_lines'), saved);
	await page.fill('#line-0-total', '');
	for (const name of ['dark', 'light']) {
		await theme(name);
		for (const [width, height, wide] of [[1600, 900, 'wide'], [390, 844, 'phone'], [320, 640, 'small']]) {
			await size(width, height); await go('/settings/categories'); await fits(`categories ${wide} ${name}`);
			if (wide !== 'small') await page.screenshot({ path: shot.path(`categories-${name}-${wide}`), fullPage: true });
		}
	}
	await size(1280, 900); await go('/settings/categories'); await box.fill('50'); await page.getByRole('button', { name: 'Save' }).click(); await page.waitForURL(/\?saved/);
	await size(1280, 770); await go('/');
	done('the % of a category counts for new entries only, and has to be from 0 to 100');
}
