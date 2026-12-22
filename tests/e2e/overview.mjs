// The overview in the browser: both reference cases, every link, the ring, the reminders. With the mouse, then with the keyboard only.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const python = (code) => execFileSync('docker', ['compose', 'exec', '-T', 'api', 'python', '-'], { input: code, encoding: 'utf8' });
const { quarters: [mockups, expenses] } = JSON.parse(readFileSync(new URL('../api/vat-cases.json', import.meta.url), 'utf8'));
const today = (moment) => python(`open("/tmp/clock", "w").write("${moment}")`);
/** Puts entries in the empty database, as the forms do. */
const fill = (entries) => python(`
import json
from datetime import UTC, datetime
from sqlalchemy import text
from kwart import entries
from kwart.db import open_db
with open_db() as db:
    db.execute(text("TRUNCATE entries, entry_lines, extraction_stats, contacts, recurring_rules, vat_reminders, drafts CASCADE")); db.commit()
    for one in json.loads(r'''${JSON.stringify(entries)}'''):
        lines = [dict(net=abs(n), rate=r, vat=abs(v), deductible=d) for n, r, v, d in one["lines"]]
        entries.create(db, entries.NewEntry(name=one["name"], direction=one["direction"], type=one.get("type", "invoice"), category=one["category"], invoice_date=one["date"],
            due_date=one.get("due"), paid_date=one.get("paid"), vat_treatment=one["treatment"], currency="EUR", lines=lines, total=sum(x["net"] + x["vat"] for x in lines)), None, datetime(2099, 1, 1, tzinfo=UTC))
`);

function tools({ page, base, shot, fits }) {
	const size = (width, height) => page.setViewportSize({ width, height });
	const ready = () => page.waitForLoadState('networkidle');
	const go = async (path = '/') => { await page.goto(base + path); await ready(); };
	const theme = async (name) => {
		await go('/settings');
		if (await page.locator('html').getAttribute('data-theme') !== name) await page.click('main form[action="/theme"] button');
		await page.waitForSelector(`html[data-theme=${name}]`);
	};
	const said = async (where = 'main') => (await page.innerText(where)).replace(/\s+/g, ' ');
	const quarter = (name) => page.getByRole('link', { name, exact: true }).locator('text').first();   // on the shape itself: the middle of its box lies beside it
	const opened = async (path) => { await page.waitForURL(base + path); await ready(); };
	const picture = async (name) => { await page.waitForTimeout(100); await fits(name); await page.screenshot({ path: shot.path(name), fullPage: true }); };
	const everywhere = async (name, path = '/') => {
		for (const colours of ['dark', 'light']) {
			await theme(colours); await go(path);
			for (const [width, height, wide] of [[1600, 900, 'wide'], [1280, 770, 'desktop'], [390, 844, 'phone'], [320, 640, 'small'], [760, 900, 'tablet']]) {
				await size(width, height); await picture(`${/^\/(vat|entries)/.exec(path)?.[1] ?? 'overview'}-${name}-${colours}-${wide}`);
				// Nothing outside its place: the amount inside the ring, the big number inside its column
				const over = await page.evaluate(() => {
					const box = (e) => e.getBoundingClientRect(), wrong = [];
					const ring = document.querySelector('.ring svg') && box(document.querySelector('.ring svg'));
					for (const p of document.querySelectorAll('.centre p')) {
						const r = document.createRange(); r.selectNodeContents(p); const b = r.getBoundingClientRect();
						const far = Math.max(...[b.left, b.right].flatMap((x) => [b.top, b.bottom].map((y) => Math.hypot(x - ring.left - ring.width / 2, y - ring.top - ring.height / 2))));
						if (far > ring.width * 0.385) wrong.push(p.textContent);
					}
					const big = document.querySelector('.kept');
					if (big) { const r = document.createRange(); r.selectNodeContents(big); if (box(r).right > box(big.parentElement).right + 1) wrong.push(big.textContent); }
					for (const a of document.querySelectorAll('.months a')) if (box(a.querySelector('span')).right > box(a.closest('td')).right + 1) wrong.push(a.textContent);
					return wrong;
				});
				assert.deepEqual(over, [], `${name} ${wide}`);
			}
		}
		await theme('dark'); await size(1280, 900);
	};

	const link = (name) => () => page.locator('main').getByRole('link', { name });
	const here = () => page.evaluate(() => { const e = document.activeElement; return (e.getAttribute('aria-label') ?? e.textContent).trim().replace(/\s+/g, ' '); });
	/** Leaves the real date, an empty database and the light theme behind, as it was. */
	const leave = async () => { fill([]); python('import os; os.remove("/tmp/clock")'); await theme('light'); await size(1280, 770); await go(); };
	return { size, ready, go, theme, said, quarter, opened, picture, everywhere, link, here, leave };
}
export { fill, today, tools, mockups, expenses };
const paid = (one) => ({ ...one, paid: ['Lumen Projects', 'Fictif Cloud'].includes(one.name) ? undefined : '2026-12-20', due: one.name === 'Lumen Projects' ? '2027-01-04' : one.name === 'Fictif Cloud' ? '2026-12-15' : undefined });

export async function overview(given) {
	const { page, base, shot, done } = given, { size, go, theme, said, quarter, opened, picture, everywhere, link, here, leave } = tools(given);
	// Nothing yet
	today('2026-12-22T12:00:00+01:00'); fill([]);
	await everywhere('empty');
	await go(); assert.match(await said(), /No entries yet/); assert.equal(await page.locator('.reminders').count(), 0);
	await page.getByRole('link', { name: 'Add by hand' }).click(); await opened('/entries/new');
	await go(); await page.locator('main').getByRole('link', { name: 'Add a document' }).click(); await opened('/add');
	done('overview without entries: one sentence and both ways to add');

	// The reference case of the mockups
	fill(mockups.entries.map(paid));
	await everywhere('mockup');
	await everywhere('mockup', '/entries?period=2026-Q4');
	await go(); let text = await said();
	for (const part of ['Kept this quarter, after VAT € 21.248 € 30.520,00 in − € 7.742,40 out − € 1.529,85 VAT estimated. Before company tax.', 'Includes € 6.400,00 to receive and € 480,00 to pay.',
		'VAT estimated − € 1.529,85 to pay', 'In, € 30.520 Out, € 7.742', 'Oct 14.520 1.755', 'Nov 9.600 4.129', 'Dec 6.400 1.859',
		'Hardware € 2.662,00 Car and fuel € 1.754,50 Software € 1.266,50 See all', 'Fictif Cloud, overdue since 15 Dec − € 480,00 Lumen Projects, expected 4 Jan + € 6.400,00',
		'Charged to clients − € 2.520,00 Reverse charge − € 100,80 Deductible + € 1.090,95 VAT estimated, to pay − € 1.529,85 See the details']) assert.ok(text.includes(part), `${part}\nis not in\n${text}`);
	const bars = await page.evaluate(() => [...document.querySelectorAll('.months a')].map((a) => (a.querySelector('svg')?.getBoundingClientRect().width ?? 0) / Number(a.querySelector('span').textContent.replace('.', ''))));
	assert.ok(Math.max(...bars) / Math.min(...bars) < 1.02, `one scale for both sides: ${bars}`);
	assert.equal(await page.locator('table a').first().getAttribute('aria-label'), 'October 2026, money in: €\u00a014.520,00');
	assert.equal(await page.locator('.ring [aria-current=true]').getAttribute('aria-label'), 'Q4\u00a02026');
	done('overview: the first reference case, to the cent, in both themes at 1600, 1280, 760, 390 and 320 px');

	// Every link
	const follow = async (link, path, rows) => {
		await go(); await link().click(); await opened(path);
		if (rows) assert.equal(await page.locator('tbody tr').count(), rows, path);
	};
	await page.goto(`${base}/entries`); await page.fill('#search', 'nothing like this'); await page.getByRole('link', { name: 'Overview', exact: true }).first().click(); await opened('/');
	await link('December 2026, money in')().click(); await opened('/entries?period=2026-12&show=in');   // without that search
	assert.equal(await page.locator('tbody tr').count(), 1);
	await follow(link('November 2026, money out'), '/entries?period=2026-11&show=out', 3);
	await follow(link('Software'), '/entries?period=2026-Q4&show=out&category=software', 2);
	await follow(link('See all expenses'), '/entries?period=2026-Q4&show=out', 7);
	await go(); await link('Fictif Cloud')().click(); await page.waitForURL(/\/entries\/\d+\?period=all&show=unpaid$/);
	// Paying it from there changes the overview at once
	await page.getByRole('button', { name: 'Mark as paid' }).click(); await page.getByRole('dialog').getByRole('button').first().click(); await page.getByRole('dialog').waitFor({ state: 'hidden' });
	await page.getByRole('link', { name: 'Overview', exact: true }).first().click(); await opened('/');
	text = await said(); assert.match(text, /Includes € 6\.400,00 to receive\./); assert.ok(!text.includes('Fictif Cloud'));
	done('overview: the months, the categories and the unpaid entries open the right list, and a payment shows at once');

	// The second reference case, and an earlier year
	const extra = [
		{ name: 'Fictif Ancien', date: '2025-06-10', direction: 'in', category: 'consulting', treatment: 'belgium', lines: [[100000, 2100, 21000, 0]], due: '2025-07-10' },
		...['A', 'B', 'C', 'D', 'E'].map((name, i) => ({ name: `Fictif ${name}`, date: '2025-06-11', direction: 'out', category: 'other', treatment: 'exempt', lines: [[1000, 0, 0, 0]], due: i < 4 ? `2025-08-0${i + 1}` : undefined }))
	];
	fill([...expenses.entries.map((one) => ({ ...one, paid: '2026-12-20' })), ...extra]);
	await everywhere('credit');
	await go(); text = await said();
	for (const part of ['− € 191 € 0,00 in − € 201,30 out + € 10,25 VAT estimated. Before company tax.', 'VAT estimated + € 10,25 in your favour', 'Charged to clients € 0,00 Reverse charge − € 12,39 Deductible + € 22,64 VAT estimated, in your favour + € 10,25',
		'Fictif Ancien, overdue since 10 Jul 2025 + € 1.210,00 Fictif A,', 'and 2 more']) assert.ok(text.includes(part), `${part}\nis not in\n${text}`);
	assert.ok(!text.includes('Includes €')); assert.ok(!text.includes('Fictif E'));
	assert.ok(await page.locator('.kept.minus').count());
	await link('and 2 more')().click(); await opened('/entries?period=all&show=unpaid'); assert.equal(await page.locator('tbody tr').count(), 6);
	done('overview: the second reference case, a credit and a negative amount kept');
	await go(); await link('Previous year: Q4')().click(); await opened('/?quarter=2025-Q4');
	assert.match(await said(), /Kept in Q4 2025, after VAT € 0 € 0,00 in − € 0,00 out and € 0,00 VAT estimated\. Before company tax\. .*No entries in Q4 2025\. Go to Q4 2026 .*VAT estimated € 0,00 nothing to pay/);
	await quarter('Q2 2025').click(); await opened('/?quarter=2025-Q2'); assert.match(await said(), /Kept in Q2 2025, after VAT € 950 /);
	assert.match(await page.title(), /Overview, Q2\s2025/);
	await picture('overview-year-dark-desktop'); await size(390, 844); await picture('overview-year-dark-phone'); await size(1280, 900);
	await link('Next year: Q2 2026')().click(); await opened('/?quarter=2026-Q2'); await link('Go to Q4 2026')().click(); await opened('/');
	today('2026-05-05T12:00:00+02:00'); await go('/?quarter=2025-Q4'); await link('Next year: Q2 2026')().click(); await opened('/');
	const later = page.getByRole('link', { name: 'Q3 2026, not started yet' });
	assert.equal(await later.getAttribute('aria-disabled'), 'true'); await later.click({ force: true }); await page.waitForTimeout(200); assert.equal(page.url(), `${base}/`);
	await picture('overview-started-dark-desktop'); await theme('light'); await go(); await picture('overview-started-light-desktop'); await theme('dark');
	done('overview: other quarters and years; a quarter that has not started is disabled');

	// Keyboard only
	today('2026-12-22T12:00:00+01:00'); await go();
	await page.focus('#content');
	const seen = [];
	for (let i = 0; i < 25; i++) {
		await page.keyboard.press('Tab');
		if (!await page.evaluate(() => document.querySelector('main').contains(document.activeElement))) break;
		seen.push(await here());
		assert.ok(await page.evaluate(() => { const e = document.activeElement, s = getComputedStyle(e), q = e instanceof SVGElement && getComputedStyle(e.querySelector('path')); return q ? q.stroke !== 'none' : s.outlineStyle !== 'none'; }), `no visible focus on ${seen.at(-1)}`);
		if (i === 1) await shot('overview-focus');
	}
	assert.deepEqual(seen, ['Q1 2026', 'Q2 2026', 'Q3 2026', 'Q4 2026', 'Previous year: Q4 2025', ...['October', 'November', 'December'].flatMap((m) => ['in', 'out'].map((s) => `${m} 2026, money ${s}:`)).map((start) => seen.find((one) => one.startsWith(start))),
		'Car and fuel', 'Phone and internet', 'Software', 'See all expenses of Q4 2026', 'Fictif Ancien', 'Fictif A', 'Fictif B', 'Fictif C', "and 2 more entries that aren't paid yet", 'See the details of the VAT of Q4 2026']);
	await page.focus('#content'); for (let i = 0; i < 2; i++) await page.keyboard.press('Tab');
	await page.keyboard.press('Enter'); await opened('/?quarter=2026-Q2'); assert.equal(await here(), 'Q2 2026');   // the focus stays on the ring
	await page.keyboard.press('Tab'); await page.keyboard.press('Tab'); await page.keyboard.press('Enter'); await opened('/');
	for (let i = 0; i < 3; i++) await page.keyboard.press('Tab');
	await page.keyboard.press('Enter'); await opened('/entries?period=2026-10&show=out');
	done('overview with the keyboard only: order, visible focus, quarters and months');
	await leave();
}

/** The reminders, and amounts that are as long as they get. */
export async function reminders(given) {
	const { page, base, done } = given, { size, ready, go, theme, said, opened, picture, everywhere, link, here, leave } = tools(given);
	fill(mockups.entries.map(paid)); today('2027-01-13T12:00:00+01:00');
	python(`
from datetime import UTC, datetime, timedelta
from kwart.db import open_db
from kwart.models import Draft
with open_db() as db:
    for n in range(2):
        db.add(Draft(extracted={}, flags={}, file_name="fictif.pdf", file_hash=bytes(32), source="pdf", state="failed", problem="heavy", expires_at=datetime.now(UTC) + timedelta(days=60)))
    db.commit()
`);
	await everywhere('reminders');
	await go(); assert.match(await said('.reminders'), /Your Q4 2026 VAT return is due by 25 January\. Kwart estimates € 1\.529,85 to pay\. Show Q4 2026 Done 2 documents are waiting for you\. They are erased after 24 hours\. See what is waiting/);
	await link('See what is waiting')().click(); await opened('/add');
	await go(); await link('Show Q4 2026')().click(); await opened('/?quarter=2026-Q4'); assert.match(await said(), /VAT estimated − € 1\.529,85 to pay/);
	await page.focus('#content'); await page.keyboard.press('Tab'); assert.equal(await here(), 'Done: hide the reminder about the Q4 2026 VAT return');
	await page.keyboard.press('Enter'); await page.getByText('VAT return').waitFor({ state: 'detached' });
	assert.equal(page.url(), `${base}/?quarter=2026-Q4`); assert.equal(await page.evaluate(() => document.activeElement.id), 'content');
	await go(); assert.ok(!(await said()).includes('VAT return'));
	// A quarter without entries has a reminder only once the start date has passed
	today('2027-04-01T00:00:00+02:00'); await go(); assert.equal(await page.getByText('VAT return').count(), 0);
	const start = async (text) => { await go('/settings'); await page.fill('#start', text); await page.getByRole('button', { name: 'Save the start date' }).click(); };
	await start('soon'); assert.match(await page.textContent('[role=alert]'), /Type a date, such as/); await picture('start-date-wrong');
	for (const colours of ['light', 'dark']) { await theme(colours); for (const width of [1600, 1280, 390]) { await size(width, 900); await go('/settings'); await picture(`start-date-${colours}-${width}`); } } await size(1280, 900);
	await start('01/01/2027'); await page.getByText('Start date saved.').waitFor(); assert.equal(await page.inputValue('#start'), '01/01/2027');
	await go('/?quarter=2026-Q4'); assert.match(await said('.kept'), /30\.520|21\.248/);   // from before it, but with entries
	await go('/?quarter=2026-Q3'); assert.match(await page.title(), /^(?!.*Q3)/);
	await go('/entries/new'); const before = page.getByText('This invoice is from before your start date.');
	await page.fill('#invoice_date', '31/12/2026'); await before.waitFor(); await picture('before-start-form'); await page.fill('#invoice_date', '01/01/2027'); await before.waitFor({ state: 'detached' });
	await go(); assert.match(await said('.reminders'), /Your Q1 2027 VAT return is due by 25 April\. Kwart estimates nothing to pay\./);
	await page.getByRole('button', { name: 'Done' }).click(); await page.getByText('VAT return').waitFor({ state: 'detached' });
	await start(''); await page.getByText('Start date saved.').waitFor(); assert.equal(await page.inputValue('#start'), '');
	for (const day of ['2027-01-24', '2027-01-25', '2027-01-26']) { today(`${day}T12:00:00+01:00`); await go('/?quarter=2026-Q4'); assert.doesNotMatch(await said('nav.ring'), /due|January/); }
	fill(expenses.entries); today('2027-01-02T12:00:00+01:00'); await go();
	assert.match(await said('.reminders'), /Your Q4 2026 VAT return is due by 25 January\. Kwart estimates € 10,25 in your favour\./);
	done('overview: the VAT return is reminded until "Done", once per quarter, and waiting documents are named');

	// The payment of the VAT itself: a note, that never blocks saving
	const note = page.getByText("Don't enter your VAT payment here. Kwart already takes it off in the VAT estimate.");
	await go('/entries/new'); await page.selectOption('#category', 'software'); assert.equal(await note.count(), 0);
	await page.selectOption('#category', 'taxes_contributions'); await note.waitFor();
	assert.equal(await page.getAttribute('#category', 'aria-describedby'), await note.getAttribute('id'));
	await page.fill('#party_name', 'Fictif Social'); await page.fill('#invoice_date', '01/12/2026'); await page.fill('#line-0-total', '100'); await size(390, 844); await picture('vat-payment-dark-phone'); await size(1280, 900); await picture('vat-payment-dark-desktop');
	await page.getByRole('button', { name: 'Save entry' }).click(); await page.waitForURL(/\/entries\?.*saved=/); await ready();
	await page.getByRole('link', { name: 'Fictif Social' }).click(); await page.waitForURL(/\/entries\/\d+/); await page.getByRole('link', { name: 'Edit', exact: true }).click(); await page.waitForURL(/\/edit/); await note.waitFor();
	done('the note about the VAT payment: by hand, when editing, and saving still works');

	// Amounts that are as long as they get
	today('2026-12-22T12:00:00+01:00');
	const large = (net, direction, date) => ({ name: 'Fictif Immense', date, direction, category: 'other', treatment: direction === 'in' ? 'belgium' : 'exempt', lines: [[net, direction === 'in' ? 2100 : 0, direction === 'in' ? Math.round(net * 0.21) : 0, 0]] });
	fill([large(123456700, 'in', '2026-10-05')]); await everywhere('million'); await go(); assert.match(await said(), /€ 1\.234\.567 /);
	fill([large(587889048, 'in', '2026-11-05'), large(711345600, 'out', '2026-12-05'), { ...large(123456, 'out', '2026-10-05'), type: 'credit_note' }]); await everywhere('minus-million');
	await go(); assert.match(await said(), /VAT estimated − € 1\.234\.567,00 to pay/); assert.match(await said(), /Oct 0 −\s?1\.235/);
	assert.equal(await page.locator('tbody tr').first().locator('svg').count(), 0);   // no bar where credit notes exceed the rest
	fill([{ name: 'Fictif Immense', date: '2026-10-05', direction: 'out', category: 'other', treatment: 'belgium', lines: [[587889471, 2100, 123456789, 10000]] }]); await everywhere('credit-million');
	await go(); assert.match(await said(), /VAT estimated \+ € 1\.234\.567,89 in your favour/);
	fill([large(82000000000, 'in', '2026-10-05')]); await everywhere('billion');
	done('overview: € 1.234.567 and more stay inside the ring and the column');
	await leave();
}
