// Entries in the browser: by hand, finding, correcting, paying, deleting and bringing back. With the mouse, then with the keyboard only.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';

const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Brussels' }).format(new Date());
const typed = (iso, days = 0) => new Date(Date.parse(iso) + days * 86_400_000).toISOString().slice(0, 10).split('-').reverse().join('/');
const quarter = `${today.slice(0, 4)}-Q${Math.ceil(Number(today.slice(5, 7)) / 3)}`;

/** 2,000 invented entries in 2024, a year that nothing else here uses. */
const MANY = `
from datetime import date, timedelta
from sqlalchemy import insert, select
from kwart import entries
from kwart.db import open_db
from kwart.models import Category, Contact, Entry, EntryLine
with open_db() as db:
    category = db.scalar(select(Category.id).where(Category.key == "software"))
    people = [Contact(name=f"Fictif {i}", name_hash=entries.hash_name(f"Fictif {i}")) for i in range(200)]
    db.add_all(people); db.flush()
    ids = list(db.scalars(insert(Entry).returning(Entry.id), [dict(direction="out", type="invoice", contact_id=people[i % 200].id, category_id=category,
        invoice_number=f"N-{i}", invoice_date=date(2024, 1, 1) + timedelta(days=i % 366), vat_treatment="belgium", source="manual") for i in range(2000)]))
    db.execute(insert(EntryLine), [dict(entry_id=n, net_cents=10000, vat_rate_bp=2100, vat_cents=2100, deductible_bp=10000) for n in ids])
    db.commit()
`;

export async function entries({ page, base, samples, shot, fits, done }) {
	const size = (width, height) => page.setViewportSize({ width, height });
	const theme = async (name) => {
		await page.goto(`${base}/settings`);
		if (await page.locator('html').getAttribute('data-theme') !== name) await page.click('main form[action="/theme"] button');
		await page.waitForSelector(`html[data-theme=${name}]`);
	};
	const ready = () => page.waitForLoadState('networkidle');
	const go = async (path) => { await page.goto(base + path); await ready(); };
	const fill = async (values) => { for (const [id, value] of Object.entries(values)) await page.fill(`#${id}`, value); };
	const values = (...ids) => Promise.all(ids.map((id) => page.inputValue(`#${id}`)));
	const money = async () => (await page.innerText('.panel section')).replace(/\s+/g, ' ');
	const button = (name) => page.getByRole('button', { name, exact: true });
	const row = (name) => page.locator('tbody tr', { hasText: name });
	const said = async (name) => (await row(name).innerText()).replace(/\s+/g, ' ');
	const listed = async (url) => { await page.waitForURL(url); await page.locator('tbody tr').first().waitFor(); };
	const picture = async (name) => { await page.waitForTimeout(150); await shot(name); await fits(name); };
	const search = async (text, count) => {
		await page.fill('#search', text);
		await page.waitForFunction((n) => document.querySelectorAll('tbody tr').length === n, count);
	};

	// From "Add a document" to the example of the task
	await size(1280, 900); await theme('dark'); await go('/add');
	if (await page.locator('#vat').count()) { await fill({ name: samples.name, vat: samples.vat }); await page.click('form.steps .button'); }   // when this part runs alone
	await page.getByRole('link', { name: 'Enter it by hand' }).click(); await page.waitForURL(/\/entries\/new$/); await ready();
	assert.equal(await page.evaluate(() => document.activeElement.id), 'party_name');
	await button('Save entry').click();
	assert.match(await page.textContent('[role=alert]'), /Still needed: Name, Invoice date, Category, VAT lines/);
	await fill({ party_name: 'Motorent Éclair', invoice_number: 'MR-12-2204', invoice_date: typed(today), due_date: typed(today, -2), paid_date: typed(today, 1), note: "Dîner d'équipe" });
	await page.selectOption('#category', 'car_fuel'); assert.deepEqual(await values('line-0-deductible'), ['50']);
	await page.locator('#line-0-total').pressSequentially('499,00');
	assert.deepEqual(await values('line-0-net', 'line-0-vat', 'line-0-total'), ['412,40', '86,60', '499,00']);
	assert.match(await money(), /€ 499,00 VAT you can deduct \+ € 43,30 Real cost € 455,70/);
	await button('Save entry').click(); assert.match(await page.textContent('[role=alert]'), /can't be in the future/);
	await fill({ paid_date: '' });
	assert.equal(await page.locator('[role=alert]').count(), 0);
	await picture('new-dark-desktop');
	done('by hand: what is needed is said, a total gives net and VAT, and the summary has the amounts of the task');

	// Typed amounts stay
	await fill({ 'line-0-vat': '86,61' }); assert.deepEqual(await values('line-0-net', 'line-0-total'), ['412,39', '499,00']);
	await fill({ 'line-0-net': '400,00' });
	assert.match(await page.textContent('.advice'), /Net and VAT give €\s486,61, not this total/); assert.equal((await values('line-0-total'))[0], '499,00');
	await button('Save entry').click(); assert.match(await page.textContent('[role=alert]'), /don't add up/);
	await page.getByRole('button', { name: /^Use/ }).click(); assert.equal((await values('line-0-total'))[0], '486,61');
	await fill({ 'line-0-net': '', 'line-0-vat': '', 'line-0-total': '' }); await fill({ 'line-0-total': '499' });
	assert.deepEqual(await values('line-0-net', 'line-0-vat'), ['412,40', '86,60']);
	// Two rates, then the other cases of the summary
	await button('Add another VAT rate').click(); await page.selectOption('#line-1-rate', '600'); await fill({ 'line-1-net': '100' });
	assert.deepEqual(await values('line-1-vat', 'line-1-total', 'line-1-deductible'), ['6,00', '106,00', '50']);
	assert.match(await money(), /€ 605,00 VAT you can deduct \+ € 46,30 Real cost € 558,70/);
	await page.getByRole('button', { name: 'Remove line 2' }).click();
	await page.selectOption('#vat_treatment', 'reverse_charge_eu');
	assert.match(await money(), /€ 499,00 VAT estimated, reverse charge − € 104,79 VAT you can deduct \+ € 52,40 Real cost € 551,39/);
	await page.selectOption('#vat_treatment', 'exempt'); assert.match(await money(), /^ ?Total € 499,00 Real cost € 499,00 ?$/);
	await page.selectOption('#vat_treatment', 'belgium'); await page.getByText('Money in', { exact: true }).click();
	assert.match(await money(), /€ 499,00 VAT you charged − € 86,60 Yours before tax € 412,40/); await picture('new-in-dark-desktop');
	await page.getByText('Money out', { exact: true }).click(); await page.selectOption('#category', 'car_fuel');
	assert.match(await money(), /€ 499,00 VAT you can deduct \+ € 43,30 Real cost € 455,70/);
	done('typed amounts are never replaced without asking; several rates and every kind of summary');

	// Leaving
	await page.getByRole('link', { name: 'Entries', exact: true }).click(); await page.getByRole('heading', { name: 'Leave without saving?' }).waitFor(); await picture('leave-dark');
	await button('Stay here').click(); assert.equal((await values('party_name'))[0], 'Motorent Éclair');
	await page.goBack().catch(() => {}); await button('Stay here').click(); assert.match(page.url(), /\/entries\/new$/);
	await button('Save entry').click(); await listed(new RegExp(`/entries\\?period=${quarter}&saved=\\d+$`));
	await page.getByText('Entry saved.').waitFor();
	assert.equal(await page.locator('tr.fresh').count(), 1); await picture('saved-row-dark');
	assert.match(await said('Motorent Éclair'), /Overdue since .*Mark as paid.*86,60.*− 499,00/s);
	assert.equal(await row('Motorent Éclair').locator('.long').evaluate((e) => { const probe = document.body.appendChild(document.createElement('i')); probe.style.setProperty('color', 'var(--accent-text)'); const wanted = getComputedStyle(probe).color; probe.remove(); return getComputedStyle(e).color === wanted; }), true);
	done('leaving asks first; after saving, the list shows the new entry');

	// Known contact, same number, credit note
	await page.getByRole('link', { name: 'Add by hand' }).click(); await page.waitForURL(/\/entries\/new/); await ready();
	await page.locator('#party_name').pressSequentially('eclair'); await page.locator('#contacts li').waitFor(); await picture('contacts-dark');
	await page.locator('#contacts li').click();
	assert.deepEqual(await values('party_name', 'category', 'line-0-deductible'), ['Motorent Éclair', 'car_fuel', '50']);
	await fill({ invoice_number: 'mr 12/22.04', invoice_date: typed(today), 'line-0-net': '100' }); await page.selectOption('#doc_type', 'credit_note');
	assert.match(await money(), /− € 121,00/);
	await button('Save entry').click(); await page.locator('.ask').waitFor(); await picture('new-duplicate-dark');
	assert.match(await page.textContent('.ask'), /already have/);
	await fill({ invoice_number: 'CN-1' }); assert.equal(await page.locator('.ask').count(), 0);
	// With a slow answer: the question of the earlier attempt must not come back before the new answer is here
	const slow = async (route) => { if (route.request().method() === 'POST') await new Promise((r) => setTimeout(r, 1000)); await route.continue(); };
	await page.route('**/entries/new*', slow);
	await fill({ invoice_number: 'MR-12-2204' }); await button('Save entry').click(); await page.waitForTimeout(400); assert.equal(await page.locator('.ask').count(), 0);
	await page.locator('.ask').waitFor(); await page.unroute('**/entries/new*', slow);
	await button("Yes, it's a different one").click(); await listed(/saved=/);
	assert.match(await said('credit note'), /\+ 121,00/);
	done('a known contact fills in the rest, the same number is asked, and a credit note is typed without a minus');

	// Finding
	const all = await page.locator('tbody tr').count();
	await search('eclair', 2); assert.match(await page.textContent('dd.out'), /€\s378,00/);
	for (const text of ['499', '499,00', '499.00', 'EQUIPE']) await search(text, 1);
	assert.doesNotMatch(page.url(), /EQUIPE|499/); await picture('search-dark');
	await row('Motorent').getByRole('link').click(); await page.waitForURL(/\/entries\/\d+\?/); await page.getByRole('link', { name: 'Back to the list' }).click();
	await page.waitForFunction(() => document.querySelectorAll('tbody tr').length === 1); assert.equal((await values('search'))[0], 'EQUIPE');
	await page.fill('#search', 'nothing like this'); await page.getByText('Nothing found in this period').waitFor(); await picture('nothing-found-dark');
	await page.getByRole('link', { name: 'Clear the search and the filters' }).click(); await page.waitForFunction((n) => document.querySelectorAll('tbody tr').length === n, all);
	await page.getByRole('link', { name: 'Not paid yet' }).click(); await page.waitForURL(/show=unpaid/); await page.selectOption('#category', 'car_fuel'); await page.waitForURL(/category=car_fuel/);
	await page.waitForFunction(() => document.querySelectorAll('tbody tr').length === 2);
	await row('credit note').getByRole('link').click(); await page.waitForURL(/\/entries\/\d+\?/); await page.goBack(); await page.waitForURL(/show=unpaid&category=car_fuel/);
	assert.equal(await page.inputValue('#category'), 'car_fuel');
	await page.getByRole('link', { name: 'Month', exact: true }).click(); await page.waitForURL(new RegExp(`period=${today.slice(0, 7)}&show=unpaid`));
	await page.getByRole('link', { name: /^Next:/ }).click(); await page.getByText('No entries in this period').waitFor(); await picture('empty-period-dark');
	await page.getByRole('link', { name: /Go to the latest ones/ }).click(); await page.waitForURL(new RegExp(`period=${today.slice(0, 7)}`));
	await page.getByRole('link', { name: 'All', exact: true }).nth(0).click(); await page.waitForURL(/period=all/);
	done('search by name, note and amount, never in the address; filters and period stay after opening an entry');

	// Paying, correcting, deleting
	await go(`/entries?period=${today.slice(0, 4)}&show=out`); await row('Overdue').first().waitFor();
	await page.getByRole('button', { name: 'Mark Motorent Éclair as paid' }).last().click(); await picture('paid-dark');
	assert.equal((await values('paid-on'))[0], typed(today, -2)); await page.fill('#paid-on', typed(today, 1)); await page.locator('dialog .button').first().click();
	assert.match(await page.textContent('dialog [role=alert]'), /future/);
	await page.fill('#paid-on', typed(today, -1)); await page.locator('dialog .button').first().click();
	await page.locator('dialog[open]').waitFor({ state: 'detached' }).catch(() => {}); await search('equipe', 1); assert.match(page.url(), /period=\d{4}&show=out$/);
	await page.waitForFunction(() => /Paid/.test(document.querySelector('tbody .long')?.textContent));
	await row('Motorent').getByRole('link').click(); await page.waitForURL(/\/entries\/\d+\?/); await ready();
	const where = page.url().replace(/\?.*/, '');
	assert.match(await page.locator('main').innerText(), /Typed by hand/); assert.match(await page.textContent('.status'), new RegExp(`Paid ${typed(today, -1)}`));
	// The same summary as the form showed, and the due date again as the proposal
	const summed = async () => (await page.innerText('main section[aria-label]')).replace(/\s+/g, ' ').trim();
	assert.equal(await summed(), 'VAT you can deduct + € 43,30 Real cost € 455,70');
	await picture('entry-page-dark');
	await button('Mark as not paid').click(); await button('Mark as paid').waitFor(); assert.match(await page.textContent('.status'), /Overdue/);
	await button('Mark as paid').click(); assert.equal((await values('paid-on'))[0], typed(today, -2)); await page.keyboard.press('Escape');
	await page.getByRole('link', { name: 'Edit', exact: true }).click(); await page.waitForURL(/\/edit/); await ready(); await picture('edit-dark');
	assert.deepEqual(await values('party_name', 'invoice_number', 'line-0-net', 'line-0-vat', 'line-0-total', 'line-0-deductible', 'note'),
		['Motorent Éclair', 'MR-12-2204', '412,40', '86,60', '499,00', '50', "Dîner d'équipe"]);
	await fill({ 'line-0-net': '500' }); assert.deepEqual(await values('line-0-vat', 'line-0-total'), ['105,00', '605,00']);
	await fill({ note: 'Third year' }); await button('Save changes').click(); await page.getByText('Changes saved.').waitFor();
	assert.match(await page.textContent('.total'), /605,00/); assert.match(await page.locator('main').innerText(), /Third year/);
	await button('Delete').click(); assert.match(await page.textContent('dialog[open] h2'), /Delete Motorent Éclair, €\s605,00, of/); await picture('delete-dark');
	await page.keyboard.press('Escape'); await button('Delete').click(); await page.locator('dialog[open]').getByRole('button', { name: 'Delete' }).click();
	await page.waitForURL(/deleted=\d+/); await page.getByText('Motorent Éclair deleted.').waitFor(); await picture('undo-dark');
	assert.equal((await page.goto(where)).status(), 404); await page.goBack(); await ready(); assert.match(page.url(), /period=\d{4}&show=out&deleted=/);
	await button('Undo').click(); await button('Yes, restore it').click(); await page.getByText('Entry restored.').waitFor(); assert.match(await said('605,00'), /Motorent/);
	done('mark as paid and undo it, edit, delete with a confirmation, and undo');

	// The bin at the end of a row: at once, and back with Undo
	const bin = (name) => page.getByRole('button', { name });
	const total = await page.locator('tbody tr').count();
	await row('credit note').hover();
	const look = await row('credit note').evaluate((tr) => {
		const [first, last] = [tr.cells[0], tr.cells[6]], edge = tr.getBoundingClientRect(), panel = document.createElement('i');
		panel.style.background = 'var(--panel)'; document.body.append(panel); const colour = getComputedStyle(panel).backgroundColor; panel.remove();
		const icon = last.querySelector('button').getBoundingClientRect(), main = document.querySelector('.head').getBoundingClientRect();
		return { hover: getComputedStyle(tr).backgroundColor === colour, left: getComputedStyle(first).paddingLeft, right: getComputedStyle(last).paddingRight, edges: [edge.left - main.left, edge.right - main.right], inside: edge.right - icon.right,
			apart: icon.left - tr.querySelector('.payment button').getBoundingClientRect().right };
	});
	assert.deepEqual([look.hover, look.left, look.right, look.edges.map(Math.round)], [true, '16px', '16px', [0, 0]]); assert.ok(look.inside >= 16 && look.apart > 100, JSON.stringify(look));
	await picture('row-hover-dark');
	await bin(/^Delete Motorent Éclair, € 121,00, of \d/).or(bin(/^Delete Motorent Éclair, −.€.121,00, of \d/)).click(); await page.waitForURL(/deleted=\d+/);
	assert.equal(await page.locator('dialog[open]').count(), 0); await page.getByText('Motorent Éclair deleted.').waitFor();
	await page.waitForFunction((n) => document.querySelectorAll('tbody tr').length === n, total - 1); await picture('bin-undo-dark');
	await button('Undo').click(); await button('Yes, restore it').click(); await page.getByText('Entry restored.').waitFor(); await page.waitForFunction((n) => document.querySelectorAll('tbody tr').length === n, total);
	done('the bin deletes at once with Undo, has a name, and sits apart from "Mark as paid"');

	// Deleted entries, and one that has a double meanwhile
	const remove = async () => { await go(where.replace(base, '')); await button('Delete').click(); await page.locator('dialog[open]').getByRole('button', { name: 'Delete' }).click(); await page.waitForURL(/deleted=/); };
	await remove(); await ready();
	await page.getByRole('link', { name: 'Deleted entries' }).click(); await page.waitForURL(/entries\/deleted/); await ready();
	assert.match(await page.locator('main').innerText(), /30 days left/); await picture('deleted-dark');
	await page.getByRole('button', { name: 'Restore Motorent Éclair' }).click(); await page.locator('.ask').waitFor(); await picture('restore-ask-dark'); // the credit note has the same number
	await button('Leave it deleted').click(); assert.equal(await page.locator('.ask').count(), 0);
	await page.getByRole('button', { name: 'Restore Motorent Éclair' }).click(); await button('Yes, restore it').click(); await page.getByText('Entry restored.').waitFor();
	done('deleted entries show the days left, and restoring a double asks first');

	// With the keyboard only
	const focused = () => page.evaluate(() => {
		const e = document.activeElement, s = getComputedStyle(e.closest('.sides label') ?? e), at = e.getBoundingClientRect(), header = document.querySelector('header').getBoundingClientRect();
		const inside = !e.closest('header, dialog, .skip');
		return { name: e.id || e.getAttribute('aria-label') || e.textContent.trim(), visible: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2, hidden: inside && (at.top < header.bottom || at.bottom > innerHeight) };
	});
	const reach = async (name, back = false) => {
		for (let i = 0; i < 90; i++) {
			const now = await focused();
			if (now.name === name) { assert.ok(now.visible, `no visible focus on ${name}`); assert.ok(!now.hidden, `${name} is under the header or outside the window`); return; }
			await page.keyboard.press(back ? 'Shift+Tab' : 'Tab');
		}
		assert.fail(`the keyboard can't reach ${name}`);
	};
	const press = async (name, key = 'Enter') => { await reach(name); await page.keyboard.press(key); };
	const write = async (id, text) => { await reach(id); await page.keyboard.press('Control+A'); await page.keyboard.type(text); };
	await size(1280, 620); await go('/entries'); await press('Add by hand'); await page.waitForURL(/\/new/); await ready();
	await page.keyboard.type('motor'); await page.keyboard.press('ArrowDown'); await page.keyboard.press('Enter'); assert.equal((await values('party_name'))[0], 'Motorent Éclair');
	await write('invoice_number', 'KEY-1'); await write('invoice_date', typed(today)); await write('line-0-total', '121'); await press('Save entry');
	await listed(/saved=/); await ready(); assert.equal((await focused()).name, 'Motorent Éclair');
	await reach('search', true); await page.keyboard.type('key-1'); await page.waitForFunction(() => document.querySelectorAll('tbody tr').length === 1);
	await press('Mark Motorent Éclair as paid'); await page.locator('dialog[open]').waitFor(); await press('Mark as paid');
	await page.waitForFunction(() => /Paid/.test(document.querySelector('tbody .long')?.textContent)); await page.waitForTimeout(300);
	assert.equal((await focused()).name, 'Motorent Éclair'); await page.keyboard.press('Enter'); await page.waitForURL(/\/entries\/\d+/); await ready();
	await press('Edit'); await page.waitForURL(/\/edit/); await ready(); await write('line-0-total', '242'); await press('Save changes'); await page.getByText('Changes saved.').waitFor(); await ready();
	assert.match(await page.textContent('.total'), /242,00/);
	await press('Delete'); assert.equal((await focused()).name, 'Keep it'); await reach('Delete', true); await page.keyboard.press('Enter');
	await page.waitForURL(/deleted=/); await ready(); await press('Undo'); await page.getByText('Entry restored.').waitFor(); await ready();
	// The bin too
	const count = await page.locator('tbody tr').count(); await go('/entries'); await reach('search'); await page.keyboard.type('key-1'); await page.waitForFunction(() => document.querySelectorAll('tbody tr').length === 1);
	const label = await page.locator('tbody .bin button').getAttribute('aria-label'); await press(label); await page.waitForURL(/deleted=/); await ready();
	await press('Undo'); await page.getByText('Entry restored.').waitFor(); await ready(); assert.ok(count);
	done('the same with the keyboard only, always with a visible focus that the header never covers');

	// The header, while scrolling through many entries
	execFileSync('docker', ['compose', 'exec', '-T', 'api', 'python', '-'], { input: MANY });
	await go('/entries');
	const started = Date.now(); await page.goto(`${base}/entries?period=2024`); await page.locator('tbody tr').nth(1999).waitFor(); const opened = Date.now() - started;
	await ready(); const asked = Date.now(); await search('fictif 199', 10); const searched = Date.now() - asked;
	console.log(`     2,000 entries in the browser: page ${opened} ms, search ${searched} ms`); assert.ok(searched < 1000, `the search took ${searched} ms`);
	const answers = [];
	for (const quarter of [1, 2, 3, 4]) { const from = Date.now(); const answer = await page.request.get(`${base}/vat?quarter=2024-Q${quarter}&open=charged.reverse.deductible`); await answer.body(); answers.push(Date.now() - from); assert.equal(answer.status(), 200); }
	console.log(`     2,000 entries: the VAT page answers in ${Math.max(...answers)} ms at most`); assert.ok(Math.max(...answers) < 500, `the VAT page took ${answers} ms`);
	await search('', 2000);
	const link = page.locator('tbody a'); await link.nth(60).focus();
	for (const key of [...Array(12).fill('Shift+Tab'), ...Array(30).fill('Tab')]) { await page.keyboard.press(key); const now = await focused(); assert.ok(!now.hidden && now.visible, `${now.name} is hidden after ${key}`); }
	assert.equal(await page.evaluate(() => document.querySelector('header').getBoundingClientRect().top), 0); await picture('scrolled-dark');
	done('the header stays at the top and never covers what has the focus');

	// Hover and bold in the menu move nothing
	await size(1280, 900); await go('/');
	const lefts = () => page.locator('.tabs a').evaluateAll((all) => all.map((e) => e.getBoundingClientRect().left)); const before = await lefts();
	await go('/vat'); assert.deepEqual(await lefts(), before);
	await page.hover('.tabs a >> nth=1');
	assert.ok(await page.evaluate(() => { const [, hovered] = document.querySelectorAll('.tabs a'), here = document.querySelector('.tabs a[aria-current]'); return getComputedStyle(hovered).backgroundColor === getComputedStyle(here).backgroundColor && getComputedStyle(hovered).color === getComputedStyle(document.body).color; }));
	await shot('menu-hover-dark');
	done('hovering and the bold current page move nothing in the menu');

	// Every new screen in both themes, wide and on a phone
	for (const name of ['dark', 'light']) {
		await theme(name);
		for (const [width, height, kind] of [[1600, 1000, 'wide'], [390, 844, 'phone'], [320, 640, 'small']]) {
			await size(width, height);
			for (const [screen, path] of [['entries', '/entries'], ['new', '/entries/new'], ['entry-page', new URL(where).pathname], ['edit', `${new URL(where).pathname}/edit`], ['deleted', '/entries/deleted']]) {
				await go(path); await fits(`${screen} ${kind} ${name}`); if (kind !== 'small') await page.screenshot({ path: shot.path(`${screen}-${name}-${kind}`), fullPage: true });
			}
		}
	}
	// On a phone: from the add page to a saved entry
	await size(390, 844); await go('/add'); await page.getByRole('link', { name: 'Enter by hand' }).click(); await page.waitForURL(/\/new/); await ready();
	await fill({ party_name: 'Fuel', invoice_date: typed(today), 'line-0-total': '84,50' }); await page.selectOption('#category', 'car_fuel');
	await button('Save entry').click(); await listed(/saved=/); await picture('saved-row-phone-light');
	assert.match((await page.innerText('tr.fresh')), /not paid yet/); assert.equal(await page.locator('tbody .bin button').first().isVisible(), false);
	await size(1280, 770); await go('/');
	done('the new screens fit at 1600, 390 and 320 px in both themes, and an entry can be added on a phone');
}
