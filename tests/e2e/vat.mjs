// Task 05 in the browser: money in or out, correcting a category, and the VAT page. Every name is invented.
import assert from 'node:assert/strict';
import { expenses, fill, mockups, today, tools } from './overview.mjs';

/** The key pressed on something, reached with Tab only. */
const presser = (page) => async (name, key = 'Enter') => {
	for (let i = 0; i < 90; i++) {
		const [here, visible] = await page.evaluate(() => {
			const e = document.activeElement, s = getComputedStyle(e.closest('.sides label') ?? e);
			return [(e.getAttribute('aria-label') ?? (e.id && e.matches('input, select') ? e.id : e.textContent)).trim().replace(/\s+/g, ' '), s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2];
		});
		if (typeof name === 'string' ? here === name : name.test(here)) { assert.ok(visible, `no visible focus on ${name}`); if (key) await page.keyboard.press(key); return; }
		await page.keyboard.press('Tab');
	}
	assert.fail(`the keyboard can't reach ${name}`);
};
const CLIENT = 'NORTHBRIDGE FACILITIES MANAGEMENT LIMITED', MAKER = 'Musterfirma Nirgendwo GmbH';

export async function direction(given) {
	const { page, base, samples, shot, fits, done } = given, { size, go, theme, picture } = tools(given), press = presser(page);
	const value = (id) => page.inputValue(`#${id}`);
	const side = () => page.locator('.details .sides input:checked').inputValue();
	const upload = async (name) => {
		await go('/add');
		const before = await page.locator('.waiting li').count();
		await page.setInputFiles('#files', { name: `invented-${name}.pdf`, mimeType: 'application/pdf', buffer: Buffer.from(samples.files[name], 'base64') });
		await page.waitForFunction((n) => document.querySelectorAll('.waiting li').length === n && !document.querySelector('.waiting progress'), before + 1);
		await page.locator('.waiting li').first().getByRole('link').first().click(); await page.waitForURL(/\/add\/\d+$/); await page.waitForLoadState('networkidle');
		await page.locator('.document img').first().evaluate((img) => img.decode());
	};
	const answerAll = async () => { while (await page.locator('.ask .yes').count()) await page.locator('.ask .yes').last().click(); };
	const save = async () => { await page.getByRole('button', { name: 'Save and erase the document' }).click(); await page.getByText('Entry saved, document erased.').waitFor(); };

	fill([]); await size(1280, 900); await go('/add');
	if (await page.locator('#name').count()) { await page.fill('#name', samples.name); await page.fill('#vat', samples.vat); await page.click('form.steps .button'); await page.getByRole('heading', { name: 'Drop your files here' }).waitFor(); }
	await theme('dark');

	// The layout that was read as Money out
	await upload('sale');
	assert.deepEqual([await side(), await value('party_name'), await value('vat_number'), await value('country'), await value('vat_treatment')], ['in', CLIENT, 'GB987654321', 'GB', 'outside_eu']);
	assert.ok(!/Did you send/.test(await page.innerText('main'))); await shot('direction-sale-dark');
	await page.locator('#party_name-note button').click(); await page.waitForTimeout(300); assert.equal(await page.locator('aside rect').count(), 1);
	await page.selectOption('#category', 'consulting'); await answerAll(); await save();
	await go('/?quarter=2026-Q4');
	done('an invoice with BILL FROM and BILL TO side by side is money in, with the right client');

	// The same company as a sender: known as a client only
	await upload('purchase');
	assert.match(await page.textContent('.ask'), /Did you send this invoice, or receive it\?.*This contact has always been on the other side until now\./s);
	assert.equal(await side(), 'out'); await shot('direction-known-dark');
	await page.getByRole('button', { name: 'I received it, money out' }).click(); assert.equal(await side(), 'out'); assert.equal(await value('party_name'), CLIENT);
	assert.equal(await value('category'), '');   // not the category of a sale
	done('a known client on a document that says money out gives the question');

	// Two companies that are both unknown. What was typed stays, everything else follows the answer
	await upload('strangers');
	assert.match(await page.textContent('.ask'), /Kwart didn't find your company on the document\./);
	assert.equal(await page.locator('.ask .yes').count(), 1); assert.equal((await page.locator('.ask .yes').textContent()).trim(), 'I received it, money out');
	for (const colours of ['light', 'dark']) { const url = page.url(); await theme(colours); await page.goto(url); await page.waitForLoadState('networkidle'); for (const [width, wide] of [[1600, 'wide'], [390, 'phone'], [320, 'small']]) { await size(width, 844); await picture(`direction-ask-${colours}-${wide}`); } await size(1280, 900); }
	assert.deepEqual([await value('party_name'), await value('vat_treatment')], [MAKER, 'reverse_charge_eu']);
	await page.getByRole('button', { name: 'I sent it, money in' }).click();
	assert.deepEqual([await side(), await value('party_name'), await value('vat_number'), await value('country'), await value('vat_treatment')], ['in', CLIENT, 'GB987654321', 'GB', 'outside_eu']);
	await page.locator('.details .sides label').first().click();
	assert.deepEqual([await side(), await value('party_name'), await value('country'), await value('vat_treatment')], ['out', MAKER, 'DE', 'reverse_charge_eu']);
	await page.fill('#party_name', 'Typed by hand'); await page.selectOption('#country', 'FR'); await page.locator('.details .sides label').last().click();
	assert.deepEqual([await side(), await value('party_name'), await value('vat_number'), await value('country')], ['in', 'Typed by hand', 'GB987654321', 'FR']);
	done('the answer changes the name, the VAT number, the country and the treatment, but not what was typed');

	// The same sender again: its side is known, the screen says why, and one press changes it
	{
		const waiting = page.url();
		await upload('one'); assert.match(await page.textContent('.ask'), /Did you send this invoice/);
		await page.getByRole('button', { name: 'I received it, money out' }).click(); await page.selectOption('#category', 'other'); await answerAll(); await save();
		await go('/add'); await upload('other');
		assert.deepEqual([await side(), /Did you send/.test(await page.innerText('main'))], ['out', false]);
		await page.getByText('Money out, like your other invoices from Atelier Fictif SRL.').waitFor();
		for (const colours of ['light', 'dark']) { const url = page.url(); await theme(colours); await page.goto(url); await page.waitForLoadState('networkidle'); for (const width of [1600, 1280, 390]) { await size(width, 844); await picture(`direction-contact-${colours}-${width}`); } await size(1280, 900); }
		await page.getByRole('button', { name: 'Change to money in' }).click();
		assert.deepEqual([await side(), await value('party_name')], ['in', 'Atelier Fictif SRL']); await page.getByText('Changed to money in.').waitFor();
		await page.getByRole('button', { name: 'Change to money out' }).click(); assert.equal(await side(), 'out');
		await page.getByText('Money out, like your other invoices from Atelier Fictif SRL.').waitFor(); await page.selectOption('#category', 'other'); await answerAll(); await save();
		await go('/settings/quality'); assert.match((await page.innerText('.types')).replace(/\s+/g, ' '), /from a known contact 1, 0 changed/); await picture('quality-known-dark');
		await page.goto(waiting); await page.waitForLoadState('networkidle');
	}
	done('a known contact: no question, the screen says where the direction comes from, and one press changes it');

	// Keyboard only
	await page.reload(); await page.waitForLoadState('networkidle'); await page.focus('#content');
	await press('I sent it, money in'); assert.equal(await side(), 'in');
	while (await page.locator('.ask .yes').count()) await press((await page.locator('.ask .yes').last().textContent()).trim());
	await press('category', 'S'); assert.notEqual(await value('category'), ''); await press('Save and erase the document'); await page.getByText('Entry saved, document erased.').waitFor();
	await go('/add'); if (await page.getByRole('button', { name: 'Remove all' }).count()) { await page.getByRole('button', { name: 'Remove all' }).click(); await page.getByRole('button', { name: 'Yes, erase' }).click(); } else { await page.getByRole('button', { name: 'Remove' }).click(); await page.locator('#remove-yes').click(); }
	await page.getByText('No documents waiting.').waitFor();
	done('the question with the keyboard only');

	// A wrong category, and 0% deducted: correcting it corrects the figures and the next proposal
	fill([{ name: 'Fictif Atelier', date: '2026-12-01', direction: 'out', category: 'insurance', treatment: 'belgium', lines: [[10000, 2100, 2100, 0], [1000, 2100, 210, 0]] }]);
	const edit = async () => { await go('/entries?period=2026-Q4'); await page.getByRole('link', { name: 'Fictif Atelier' }).click(); await page.waitForURL(/\/entries\/\d+/); await page.getByRole('link', { name: 'Edit', exact: true }).click(); await page.waitForURL(/\/edit/); await page.waitForLoadState('networkidle'); };
	const parts = async () => [await value('line-0-deductible'), await value('line-1-deductible')];
	await edit(); assert.deepEqual(await parts(), ['0', '0']);
	await page.selectOption('#category', 'hardware'); assert.deepEqual(await parts(), ['100', '100']);
	await page.selectOption('#category', 'car_fuel'); assert.deepEqual(await parts(), ['50', '50']);
	await page.fill('#line-1-deductible', '35'); await page.selectOption('#category', 'hardware'); assert.deepEqual(await parts(), ['100', '35']);
	await page.getByRole('button', { name: 'Save changes' }).click(); await page.waitForURL(/changed=1/);
	await go('/?quarter=2026-Q4'); assert.match((await page.innerText('main')).replace(/\s+/g, ' '), /Deductible \+ € 21,74/);
	await go('/entries/new'); await page.locator('#party_name').pressSequentially('atelier'); await page.locator('#contacts li').click();
	assert.equal(await value('category'), 'hardware'); assert.equal(await value('line-0-deductible'), '100');
	await fits('new entry');
	done('correcting a category: the % of each line, except a typed one, the figures, and the next proposal');
	fill([]);
	await go(); await theme('light');
}

export async function vat(given) {
	const { page, base, shot, done } = given, { size, ready, go, theme, said, opened, everywhere, link, leave } = tools(given), press = presser(page);
	const section = (name) => page.getByRole('button', { name: new RegExp(`^${name}`) });
	const rows = () => page.locator('tbody tr:visible').count();
	const ALL = '/vat?open=charged.reverse.deductible';
	today('2026-12-22T12:00:00+01:00'); fill([]); await size(1280, 900);
	await go('/vat'); assert.match(await said(), /VAT, Q4 2026 This is an estimate\. Your accountant's return is the official figure\. No VAT to show yet/);

	// The first reference case
	fill(mockups.entries); await everywhere('mockup', ALL); await everywhere('closed', '/vat');
	await go('/vat'); let text = await said();
	for (const part of ["VAT, Q4 2026 This is an estimate. Your accountant's return is the official figure.", 'VAT estimated − € 1.529,85 to pay − € 2.520,00 charged − € 100,80 reverse charge + € 1.090,95 deductible',
		'Charged to clients − € 2.520,00 Reverse charge − € 100,80 Deductible + € 1.090,95']) assert.ok(text.includes(part), `${part}\nis not in\n${text}`);
	assert.ok(!text.includes('Worth checking')); assert.equal(await rows(), 0);
	await section('Charged').click(); await page.locator('tbody tr').first().waitFor(); await opened('/vat?open=charged');
	assert.match(await said(), /Meridian Facilities Belgian VAT 12\.000,00 21% − 2\.520,00.*2 invoices to clients have no VAT\. See them/);
	await section('Reverse').click(); await section('Deductible').click(); await page.locator('table.deductible').waitFor();
	await opened(ALL); assert.equal(await rows(), 1 + 1 + 6);
	await page.evaluate(() => { for (let i = 0; i < 2; i++) for (const button of document.querySelectorAll('h2 button')) button.click(); });   // faster than the address can follow
	await page.waitForTimeout(300); await opened(ALL); assert.equal(await rows(), 1 + 1 + 6);
	text = await said(); assert.match(text, /Car and fuel 304,50 50% \+ 152,25/); assert.match(text, /the two cancel out/); assert.match(text, /1 expense has no VAT to deduct\. See it/);
	const cents = (words) => Number(words.replace(/[^\d−]/g, '').replace('−', '-'));
	for (const name of ['charged', 'reverse', 'deductible']) {
		const sum = (await page.locator(`table.${name} .last`).allInnerTexts()).map(cents).filter(Number.isFinite).reduce((a, b) => a + b, 0);
		assert.equal(sum, cents(await page.locator(`section:has(table.${name}) h2 strong`).innerText()), name);
	}
	done('the VAT page: the first reference case, its rows, totals and result, in both themes from 1600 to 320 px');

	// Opening a row and coming back, with the link and with the browser
	const y = () => page.evaluate(() => Math.round(scrollY));
	await size(1280, 500); await page.getByRole('link', { name: 'Fictif Cloud' }).last().click(); await page.waitForURL(/\/entries\/\d+\?/); await ready();
	await page.getByRole('link', { name: 'Back to VAT' }).click(); await page.waitForURL(/\/vat\?.*#deductible-\d+$/); await ready();
	assert.equal(await rows(), 8);
	assert.ok(await page.evaluate(() => { const r = document.querySelector(location.hash).getBoundingClientRect(); return r.top > 80 && r.bottom < innerHeight; }), 'the row is in view');
	await page.evaluate(() => scrollTo(0, 300)); await page.waitForTimeout(100); const before = await y();
	await page.locator('table.charged tbody tr').click(); await page.waitForURL(/\/entries\/\d+\?/); await ready(); await page.goBack(); await page.waitForURL(/\/vat\?/); await page.locator('table.deductible').waitFor(); await page.waitForTimeout(200);
	assert.equal(await rows(), 8); assert.equal(await y(), before); await size(1280, 900);
	await link('See it')().click(); await opened('/entries?period=2026-Q4&no_vat=deductible'); assert.equal(await page.locator('tbody tr').count(), 1);
	await page.getByText('Only expenses without VAT to deduct').waitFor(); await shot('vat-without-dark'); await link('Show all entries')().click(); await opened('/entries?period=2026-Q4'); assert.equal(await page.locator('tbody tr').count(), 10);
	done('a row opens its entry and leads back to the same place; entries without VAT are one click away');

	// Quarters, and coming from the overview
	const old = [{ name: 'Fictif Ancien', date: '2025-06-10', direction: 'in', category: 'consulting', treatment: 'belgium', lines: [[100000, 2100, 21000, 0], [5000, 600, 300, 0]] }];
	fill([...expenses.entries, ...old]); await everywhere('credit', ALL);
	await go('/?quarter=2025-Q2'); await page.getByRole('link', { name: 'VAT', exact: true }).first().click(); await opened('/vat?quarter=2025-Q2'); assert.match(await said(), /VAT, Q2 2025 .*− € 213,00 to pay/);
	await go('/?quarter=2025-Q2'); await link('See the details')().click(); await opened('/vat?quarter=2025-Q2');
	await section('Charged').click(); await page.locator('table.charged').waitFor(); assert.equal(await rows(), 2);
	await link('Next: Q3 2025')().click(); await opened('/vat?quarter=2025-Q3&open=charged'); assert.match(await said(), /€ 0,00 nothing to pay.*No entries in Q3 2025\. Go to Q4 2026/);
	await go('/vat?quarter=2025-Q4'); await link('Next: Q1 2026')().click(); await opened('/vat?quarter=2026-Q1');
	await go('/vat?quarter=2025-Q1'); assert.equal(await link('Previous')().count(), 0);
	await go('/vat'); assert.equal(await link('Next')().count(), 0); assert.match(await said(), /VAT estimated \+ € 10,25 in your favour € 0,00 charged − € 12,39 reverse charge \+ € 22,64 deductible/);
	done('the VAT page: quarters, the second reference case, and it opens on the quarter of the overview');

	// Worth checking
	const odd = [['Fictif Sans', 'out', 'hardware', 'belgium', [10000, 0, 0, 10000]], ['Fictif Oubli', 'out', 'hardware', 'belgium', [10000, 2100, 2100, 0]], ['Fictif Abroad', 'in', 'consulting', 'outside_eu', [10000, 2100, 2100, 0]]];
	fill(odd.map(([name, direction, category, treatment, line]) => ({ name, date: '2026-12-01', direction, category, treatment, lines: [line] })));
	await everywhere('hints', ALL); await go('/vat'); text = await said('.checks');
	for (const part of ['Fictif Sans, 1 Dec. Its treatment is Belgian VAT, but it has no VAT.', 'Fictif Oubli, 1 Dec. 0% of its VAT is deducted, while Hardware normally deducts 100%.', 'Fictif Abroad, 1 Dec. It charges VAT, but its treatment is “Outside the EU”.']) assert.ok(text.includes(part), `${part}\nis not in\n${text}`);
	const balance = await said('.result');
	for (const name of ['Fictif Sans', 'Fictif Oubli']) { await page.getByRole('button', { name: `Looks right: hide the hint about ${name}` }).click(); await page.locator('.checks').getByText(name).waitFor({ state: 'detached' }); }
	assert.equal(await said('.result'), balance); await go('/vat'); assert.equal(await page.locator('.checks li').count(), 1);
	await go('/entries?period=2026-Q4'); await page.getByRole('link', { name: 'Fictif Oubli' }).click(); await page.getByRole('link', { name: 'Edit', exact: true }).click(); await page.waitForURL(/\/edit/); await ready();
	await page.fill('#note', 'x'); await page.getByRole('button', { name: 'Save changes' }).click(); await page.waitForURL(/changed=1/);
	await go('/vat'); assert.equal(await page.locator('.checks li').count(), 2);
	done('worth checking: each hint says why, can be hidden, changes no figure, and comes back when its entry changes');

	// Keyboard only
	await go(); await page.focus('#content'); await press('See the details of the VAT of Q4 2026'); await opened('/vat');
	await page.focus('#content'); await press(/^Looks right: hide the hint about Fictif Oubli/); await page.locator('.checks').getByText('Fictif Oubli').waitFor({ state: 'detached' });
	assert.equal(await page.evaluate(() => document.activeElement.id), 'content');
	await press(/^Deductible/); await page.locator('table.deductible').waitFor(); assert.match(await page.evaluate(() => document.activeElement.textContent), /Deductible/); await shot('vat-focus');
	await page.keyboard.press('Space'); await page.locator('table.deductible').waitFor({ state: 'detached' }); await page.keyboard.press('Enter');
	await page.locator('table.deductible').waitFor(); await press('Fictif Oubli'); await page.waitForURL(/\/entries\/\d+\?/); await page.focus('#content'); await press('Back to VAT'); await page.waitForURL(/\/vat\?/); await page.locator('table.deductible').waitFor();
	done('the VAT page with the keyboard only');

	const large = (net, direction, part) => ({ name: 'Fictif Immense et ses très longues Filiales', date: '2026-10-05', direction, category: 'other', treatment: 'belgium', lines: [[net, 2100, Math.round(net * 0.21), part]] });
	fill([large(587889471, 'in', 0)]); await everywhere('million', ALL); await go('/vat'); assert.match(await said(), /− € 1\.234\.567,89 to pay/);
	fill([large(587889471, 'out', 3333), large(9999999999, 'in', 0)]); await everywhere('billion', ALL);
	const answer = await fetch(`${base}/vat`, { redirect: 'manual' }); assert.deepEqual([answer.status, answer.headers.get('location')], [303, '/sign-in']);
	done('the VAT page: very large amounts fit everywhere, and without signing in it leads to the sign-in page');
	await leave();
}
