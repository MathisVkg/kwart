// From an upload to an entry, in the browser: the questions, saving, discarding, phone, keyboard. Invented documents only.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';

export async function documents({ page, base, samples, shot, fits, done }) {
	const file = (name, kind = name) => ({ name: `invented-${name}`, mimeType: 'application/octet-stream', buffer: Buffer.from(samples.files[kind], 'base64') });
	const rows = page.locator('.waiting li');
	const inMemory = () => execFileSync('docker', ['compose', 'exec', '-T', 'api', 'ls', '/files'], { encoding: 'utf8' }).split('\n').filter(Boolean).length;
	const open = async (name, state, input = '#files') => {
		await page.setInputFiles(input, name);
		await rows.first().getByRole('link', { name: state }).click();
		await page.waitForURL(/\/add\/\d+$/);
		await page.locator('aside img').first().evaluate((img) => img.decode());
		assert.ok(await page.locator('aside img').first().evaluate((img) => img.naturalWidth) > 300);
	};
	/** Agrees with the question. About the direction, the answer is that it was received. */
	const yes = () => page.locator('.ask .yes').last().click();
	const received = async () => {
		// Once an invoice of this sender was saved, the question doesn't come back (spec 3.7)
		if (await page.locator('.known').count()) { assert.match(await page.textContent('.known'), /Money out, like your other invoices from /); return; }
		assert.match(await page.textContent('.ask'), /Did you send this invoice, or receive it\?/);
		await page.getByRole('button', { name: 'I received it, money out' }).click();
	};
	const answerAll = async () => {
		for (let i = 0; i < 9 && await page.locator('.ask .yes').count(); i++) await yes();
		await page.getByText('Everything is confirmed.').waitFor();
	};
	const save = async () => {
		await page.getByRole('button', { name: 'Save and erase the document' }).click();
		await page.getByText('Entry saved, document erased.').waitFor();
	};
	const size = (width, height) => page.setViewportSize({ width, height });
	const theme = async (name) => {
		await page.goto(`${base}/settings`);
		if (await page.locator('html').getAttribute('data-theme') !== name) await page.click('main form[action="/theme"] button');
		await page.waitForSelector(`html[data-theme=${name}]`);
	};

	// The company comes first
	await size(1280, 900); await theme('dark');
	await page.goto(`${base}/add`);
	await page.fill('#name', samples.name); await page.fill('#vat', 'BE 0123.456.789'); await page.click('form.steps .button');
	assert.match(await page.textContent('[role=alert]'), /valid Belgian VAT number/);
	assert.equal(await page.inputValue('#name'), samples.name);
	await shot('company-dark');
	await page.fill('#vat', samples.vat); await page.click('form.steps .button');
	await page.getByRole('heading', { name: 'Drop your files here' }).waitFor();
	assert.equal(await page.getByText('No documents waiting.').count(), 1);
	done('the company is asked before the first document');

	// Several files at once: one refused, two read
	await page.setInputFiles('#files', [
		{ name: 'invoice.pdf', mimeType: 'application/pdf', buffer: Buffer.concat([Buffer.from('MZ'), Buffer.alloc(3000)]) },
		{ name: 'large.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(21 * 1024 * 1024) },
		file('catering.pdf', 'pdf'), file('peppol.xml', 'xml')
	]);
	await page.getByText("This isn't a PDF, XML, JPG or PNG file.").waitFor();
	await page.getByText('This file is larger than 20 MB.').waitFor();
	await page.getByRole('link', { name: /to confirm/ }).waitFor();
	await page.getByRole('link', { name: 'Ready to save' }).waitFor();
	await shot('add-list-dark'); await fits('add with a list');
	for (const button of await page.getByRole('button', { name: 'Dismiss' }).all()) await button.focus();
	await page.getByRole('button', { name: 'Dismiss' }).first().click(); await page.getByRole('button', { name: 'Dismiss' }).click();
	await theme('light'); await page.goto(`${base}/add`); await shot('add-list-light'); await theme('dark'); await page.goto(`${base}/add`);
	done('several files at once: the wrong ones are refused with a reason, the others are read');

	// The question, then saving
	await page.getByRole('link', { name: /to confirm/ }).click(); await page.waitForURL(/\/add\/\d+$/);
	await page.locator('.document img').first().evaluate((img) => img.decode());
	assert.match(await page.textContent('.total'), /1\.144,05/);
	assert.equal(await page.getByText('The amounts add up.').count(), 1);
	assert.match(await page.textContent('.ask'), /2 things to confirm/); await shot('review-direction-dark'); await received();
	assert.match(await page.textContent('.ask'), /Is it due on 11 November 2026\?.*“30 dagen”/s);
	assert.equal(await page.locator('.document rect').count(), 1);
	await page.waitForLoadState('networkidle');

	// "Read from" follows the field
	const from = page.locator('#invoice_number-note');
	assert.match(await from.textContent(), /Read from “VF\/26\/0891”/);
	await page.fill('#invoice_number', 'VF/26/0892'); assert.equal(await from.count(), 0);
	await page.fill('#invoice_number', 'VF/26/0891'); assert.equal(await from.count(), 1);
	await page.fill('#total', '1144'); assert.equal(await page.locator('#total-note').count(), 0);
	await page.fill('#total', '1.144,05'); assert.equal(await page.locator('#total-note').count(), 1);
	await page.fill('#line-0-net', '526'); assert.equal(await page.locator('.source').count(), 0);
	await page.fill('#line-0-net', '525,00'); await page.fill('#line-0-vat', '110,25'); assert.equal(await page.locator('.source').count(), 1);
	done('"Read from" disappears after a change, and comes back with the original value');

	// The viewer
	const state = (where = 'aside') => page.evaluate((where) => {
		const box = document.querySelector(`${where} .pages`), stack = box.firstElementChild, rect = box.querySelector('rect')?.getBoundingClientRect(), view = box.getBoundingClientRect();
		return { zoom: Math.round((100 * stack.clientWidth) / box.clientWidth), left: box.scrollLeft, top: box.scrollTop, sharp: box.querySelector('img').src.endsWith('?large'),
			seen: !!rect && rect.top >= view.top && rect.bottom <= view.bottom && rect.left >= view.left && rect.right <= view.right, x: view.x, y: view.y, width: view.width, height: view.height };
	}, where);
	const button = (name, where = 'aside') => page.locator(where).getByRole('button', { name });
	const sharp = (where = 'aside') => page.waitForFunction((where) => document.querySelector(`${where} .pages img`).src.endsWith('?large'), where);
	assert.equal((await state()).zoom, 100);
	await button('Zoom out').click({ force: true }); assert.equal((await state()).zoom, 100);
	await button('Zoom in').click(); await button('Zoom in').click(); assert.equal((await state()).zoom, 150);
	await page.waitForTimeout(400); assert.equal((await state()).sharp, false);
	await button('Zoom in').click(); await sharp(); await shot('viewer-200-dark');
	assert.ok(await page.locator('aside img').first().evaluate(async (img) => { await img.decode(); return img.naturalWidth; }) > 2500);
	assert.equal(inMemory(), 4);   // two documents, a page and its sharp image
	const before = await state();
	await page.mouse.move(before.x + 200, before.y + 200); await page.mouse.down(); await page.mouse.move(before.x + 120, before.y + 90, { steps: 4 }); await page.mouse.up();
	const moved = await state();
	assert.deepEqual([Math.round(moved.left - before.left), Math.round(moved.top - before.top)], [80, 110]);
	await page.mouse.wheel(0, 100); await page.waitForTimeout(300);
	assert.deepEqual([(await state()).zoom, (await state()).top > moved.top], [200, true]);
	await page.keyboard.down('Control'); await page.mouse.wheel(0, -200); await page.keyboard.up('Control');
	await page.waitForFunction(() => document.querySelector('aside .stack').clientWidth > 2.5 * document.querySelector('aside .pages').clientWidth);
	for (let i = 0; i < 5; i++) await button('Zoom in').click({ force: true });
	assert.equal((await state()).zoom, 400);
	await button('Fit width').click(); assert.equal((await state()).zoom, 100);
	assert.equal(await page.evaluate(() => devicePixelRatio), 1);   // the page itself didn't zoom
	done('the viewer zooms with the buttons and Ctrl and the wheel, moves by dragging, and gets sharp above 150%');

	await button('Zoom in').focus();
	for (let i = 0; i < 3; i++) await page.keyboard.press('Enter');
	assert.equal((await state()).zoom, 200);
	await page.locator('aside .pages').focus(); const still = await state();
	await page.keyboard.press('ArrowDown'); await page.keyboard.press('ArrowRight'); await page.waitForTimeout(300);
	assert.ok((await state()).top > still.top && (await state()).left > still.left);
	await button('Full screen').focus(); await page.keyboard.press('Enter');
	await page.locator('dialog img').first().evaluate((img) => img.decode()); await shot('viewer-full-dark');
	assert.ok((await state('dialog')).width > 1200);
	await button('Zoom in', 'dialog').focus(); await page.keyboard.press('Enter'); assert.equal((await state('dialog')).zoom, 125);
	await page.keyboard.press('Escape'); assert.equal(await page.locator('dialog[open]').count(), 0);
	assert.equal(await page.evaluate(() => document.activeElement.textContent.trim()), 'Full screen');
	await button('Full screen').click(); await button('Close', 'dialog').click(); assert.equal(await page.locator('dialog[open]').count(), 0);
	await button('Fit width').click();
	done('the viewer with the keyboard: zoom, move, full screen, and Escape brings it back');

	for (const [field, note] of [['total', '#total-note button'], ['invoice_number', '#invoice_number-note button'], ['vat_lines', '.source button']]) {
		await button('Fit width').click(); await page.locator(note).click(); await page.waitForTimeout(300);
		const now = await state(); assert.ok(now.seen && now.zoom > 120, `${field} isn't shown: ${JSON.stringify(now)}`);
	}
	await page.locator('#invoice_number-note button').click(); await page.waitForTimeout(400); await shot('read-from-dark');
	await page.evaluate(() => scrollTo(0, 500)); await page.waitForTimeout(100);
	const sticky = await page.locator('aside .document').boundingBox(); assert.ok(sticky.y >= (await page.locator('header').boundingBox()).height && sticky.y + sticky.height <= 900, JSON.stringify(sticky));
	await size(1600, 1000); await page.evaluate(() => scrollTo(0, 0)); await button('Fit width').click(); await shot('review-wide-dark'); await fits('review at 1600 px');
	const half = (await page.locator('aside').boundingBox()).width / (await page.locator('div.review').boundingBox()).width;
	assert.ok(half > 0.45 && half < 0.52, `the document takes ${half}`);
	await size(1280, 900); await page.reload(); await page.locator('.document img').first().evaluate((img) => img.decode());
	done('"Read from" scrolls to the words, zooms and highlights them; the document stays in view and takes half of a wide screen');

	await shot('review-dark'); await fits('review');
	const url = page.url();
	await theme('light'); await page.goto(url); await page.locator('.document img').first().evaluate((img) => img.decode()); await shot('review-light');
	await theme('dark'); await page.goto(url);
	await page.waitForLoadState('networkidle'); await received();
	await page.getByRole('button', { name: 'Save and erase the document' }).click();
	assert.match(await page.textContent('[role=alert]'), /Still needed: Category/);
	await page.selectOption('#category', 'restaurants');
	assert.notEqual(await page.inputValue('#line-0-deductible'), '');
	// The deductible % follows the category, except on a line that was changed by hand
	await page.fill('#line-1-deductible', '35'); await page.selectOption('#category', 'car_fuel');
	assert.deepEqual([await page.inputValue('#line-0-deductible'), await page.inputValue('#line-1-deductible')], ['50', '35']);
	// Insurance is exempt, as a question
	await page.selectOption('#category', 'insurance');
	assert.deepEqual([await page.inputValue('#vat_treatment'), await page.inputValue('#line-0-deductible'), await page.inputValue('#line-1-deductible')], ['exempt', '0', '35']);
	assert.match(await page.textContent('.ask'), /2 things to confirm/);
	await page.selectOption('#category', 'software'); assert.deepEqual([await page.inputValue('#vat_treatment'), await page.inputValue('#line-0-deductible')], ['belgium', '100']);
	// The payment of the VAT itself would count twice: said, and nothing more
	assert.equal(await page.getByText("Don't enter your VAT payment here.").count(), 0);
	await page.selectOption('#category', 'taxes_contributions'); await page.getByText("Don't enter your VAT payment here.").waitFor(); await shot('review-vat-payment-dark');
	await page.selectOption('#category', 'software');
	assert.match(await page.textContent('.ask'), /One thing to confirm/);
	await page.fill('#line-1-deductible', '100');
	await page.selectOption('#category', 'software'); assert.equal(await page.inputValue('#line-0-deductible'), '100');
	await page.selectOption('#vat_treatment', 'exempt'); assert.equal(await page.inputValue('#line-0-deductible'), '0');
	await page.selectOption('#vat_treatment', 'belgium'); await page.selectOption('#category', 'restaurants');
	await page.getByRole('button', { name: 'Save and erase the document' }).click();
	assert.match(await page.textContent('[role=alert]'), /Answer every question first/);
	await page.fill('#total', '1.144,99');
	assert.match(await page.textContent('.entry [role=status]'), /don't add up/); await shot('review-off-dark');
	await page.fill('#total', '1144.05');
	await page.getByLabel('Note').fill('Checked with the driver');
	await answerAll(); await save(); await shot('saved-dark');
	assert.equal(await page.getByRole('link', { name: /to confirm/ }).count(), 0);
	assert.equal(inMemory(), 1);   // only the Peppol file is left, and it has no page images
	await page.getByRole('link', { name: 'See the entry' }).click(); await page.waitForURL(/\/entries\/\d+$/);
	assert.match(await page.textContent('.total'), /1\.144,05/); assert.match(await page.innerText('main'), /Checked with the driver/); await shot('entry-dark'); await fits('entry');
	done('the question is answered, the entry is saved, and its document is gone from the server');

	// The same file again
	await page.goto(`${base}/add`); await page.waitForLoadState('networkidle');
	await page.setInputFiles('#files', file('catering-copy.pdf', 'again'));
	await page.getByRole('link', { name: /to confirm/ }).waitFor();
	await page.getByText('This exact file was already uploaded.').waitFor(); await shot('duplicate-dark');
	await page.getByRole('link', { name: /to confirm/ }).click(); await page.waitForURL(/\/add\/\d+$/); await page.waitForLoadState('networkidle');
	assert.equal(await page.inputValue('#category'), 'restaurants');
	await received(); assert.match(await page.textContent('.ask'), /already have \(12\/10\/2026, €\s1\.144,05\)\. Save it anyway\?/); await shot('review-duplicate-dark');
	await page.getByRole('button', { name: "Yes, it's a different one" }).click();
	assert.match(await page.textContent('.ask'), /Is it due on/);
	await page.reload(); await page.waitForLoadState('networkidle'); await received();
	await page.getByRole('button', { name: 'Discard this one' }).click(); await page.getByText('Document erased. Nothing was saved.').waitFor();
	done('the same file again is marked, opens normally with a question, and discarding erases it');

	// Two close invoices, a copy of the first, and one with nothing optional on it. Then removing.
	const read = async (name, link = /confirm|Ready/) => {
		const before = await rows.count();
		await page.setInputFiles('#files', file(`${name}.pdf`, name));
		await page.waitForFunction((n) => document.querySelectorAll('.waiting li').length === n && !document.querySelector('.waiting progress'), before + 1);
		assert.equal(await rows.first().getByRole('link', { name: link }).count(), 1);
	};
	await read('one', '1 to confirm'); await read('other', '1 to confirm');
	assert.equal(await page.getByText('already uploaded').count(), 0);
	await read('copy', '2 to confirm'); await rows.first().getByRole('link').click(); await page.waitForURL(/\/add\/\d+$/); await page.waitForLoadState('networkidle');
	await received(); assert.match(await page.textContent('.ask'), /already have \(30\/11\/2026, €\s496,10\)/);
	await page.fill('#invoice_number', '2026-0299'); assert.equal(await page.locator('.ask').count(), 0);   // corrected: another invoice
	await page.fill('#invoice_number', '2026-0212'); assert.equal(await page.locator('.ask').count(), 1);
	await page.goto(`${base}/add`); await page.waitForLoadState('networkidle');
	done('two close invoices are no duplicates; the same supplier and number gives the question');

	await read('bare', /to confirm/); await rows.first().getByRole('link').click(); await page.waitForURL(/\/add\/\d+$/); await page.waitForLoadState('networkidle');
	const cards = [];
	await page.selectOption('#category', 'other');
	while (await page.locator('.ask').count()) {
		const title = await page.textContent('.ask h2'); cards.push(title);
		if (/No country/.test(title)) { await shot('review-absent-dark'); await page.getByRole('button', { name: 'Add it' }).click(); await page.selectOption('#ask-country', 'BE'); await page.getByRole('button', { name: 'Use this' }).click(); }
		else await yes();
	}
	assert.deepEqual(cards.filter((one) => one.startsWith('No ')), ['No VAT number on this document?', 'No country on this document?', 'No invoice number on this document?', 'No due date on this document?']);
	assert.equal(await page.inputValue('#country'), 'BE'); await save();
	done('what is optional and missing is asked once, and then no longer blocks saving');

	await read('premium', /to confirm/); await rows.first().getByRole('link').click(); await page.waitForURL(/\/add\/\d+$/); await page.waitForLoadState('networkidle');
	assert.deepEqual([await page.inputValue('#vat_treatment'), await page.inputValue('#line-0-deductible')], ['exempt', '0']);
	while (!/insurance, exempt/.test(await page.textContent('.ask h2'))) await yes();
	await shot('review-insurance-dark'); await page.click('.ask .yes'); await page.selectOption('#category', 'insurance');
	assert.equal(await page.locator('.ask').count(), 0); await save();
	done('an insurance premium is proposed as exempt, as a question');

	await page.setInputFiles('#files', file('slow.jpg', 'photo')); await page.locator('.waiting progress').waitFor();
	const count = await rows.count();
	await rows.first().getByRole('button', { name: 'Remove' }).click(); await shot('remove-dark');
	await page.keyboard.press('Escape'); assert.match(await page.evaluate(() => document.activeElement.id), /^remove-\d+$/);
	await page.keyboard.press('Enter'); assert.equal(await page.evaluate(() => document.activeElement.id), 'remove-yes'); await page.keyboard.press('Enter');
	await page.getByText('Removed and erased.').waitFor(); assert.equal(await rows.count(), count - 1);
	await page.getByRole('button', { name: 'Remove all' }).click(); await page.getByRole('button', { name: 'Keep' }).click(); assert.equal(await rows.count(), count - 1);
	await page.getByRole('button', { name: 'Remove all' }).click(); await shot('remove-all-dark'); await fits('remove all'); await page.getByRole('button', { name: 'Yes, erase' }).click();
	await page.getByText('No documents waiting.').waitFor(); assert.equal(inMemory(), 0);
	assert.equal(await page.getByRole('button', { name: 'Remove all' }).count(), 0);
	done('Remove and Remove all ask first, and erase the files, also while one is being read');
	await read('xml');

	// Peppol: nothing to confirm
	await page.getByRole('link', { name: 'Ready to save' }).click(); await page.getByRole('heading', { name: 'Peppol document' }).waitFor();
	await page.waitForLoadState('networkidle');
	assert.equal(await page.locator('.ask').count(), 0); await shot('review-peppol-dark');
	await page.selectOption('#category', 'hardware'); await save();
	await page.getByText('No documents waiting.').waitFor();
	assert.equal(inMemory(), 0);
	done('a Peppol file has nothing to confirm; after saving, the list and the folder are empty');

	// What can't be saved, and what couldn't be read
	await open(file('dollars.pdf', 'dollars'), /confirm|Ready/);
	assert.match(await page.textContent('.ask'), /in USD/); await shot('review-dollars-dark');
	assert.equal(await page.getByRole('button', { name: 'Save and erase the document' }).count(), 0);
	await page.getByRole('button', { name: 'Discard' }).click(); await page.waitForURL(/discarded/);
	await open(file('white.png', 'blank'), 'Fill it in');
	assert.match(await page.textContent('.notice'), /no readable text/); await shot('review-failed-dark');
	await page.getByRole('button', { name: 'Discard' }).click(); await page.waitForURL(/discarded/);
	done("dollars can't be saved, and an unreadable photo opens an empty review with the reason");

	// On a phone, in both themes
	await size(390, 844);
	await shot('add-phone-dark');
	await open(file('receipt.jpg', 'photo'), /confirm|Ready/, '#camera');
	assert.equal(await page.locator('header').isVisible(), false);
	await fits('phone review'); await shot('review-phone-dark');
	await page.getByRole('button', { name: 'View the document' }).click();
	await page.locator('dialog img').evaluate((img) => img.decode()); await shot('review-phone-document');
	assert.equal((await state('dialog')).zoom, 100);
	// Two fingers, as a phone sends them
	const touch = await page.context().newCDPSession(page);
	const fingers = (type, apart) => touch.send('Input.dispatchTouchEvent', { type, touchPoints: apart ? [{ x: 195 - apart, y: 400, id: 0 }, { x: 195 + apart, y: 400, id: 1 }] : [] });
	await fingers('touchStart', 40); for (const apart of [60, 80, 100]) await fingers('touchMove', apart); await fingers('touchEnd', 0);
	assert.equal((await state('dialog')).zoom, 250); await sharp('dialog'); await shot('review-phone-zoomed');
	await touch.detach();
	await page.keyboard.press('Escape'); assert.equal(await page.locator('dialog[open]').count(), 0);
	await page.getByRole('button', { name: 'Save and erase the document' }).click();
	assert.ok(await page.locator('#category').isVisible());   // the details open where something is missing
	assert.equal(await page.locator('#total-note button').count(), 0);   // a photo: where the words stand isn't known
	await page.selectOption('#category', 'other'); await fits('phone review, details'); await page.screenshot({ path: shot.path('review-phone-details'), fullPage: true });
	while (!/Was it paid on/.test(await page.textContent('.ask h2'))) await yes();
	await shot('review-paid-phone-dark');
	await answerAll(); assert.notEqual(await page.inputValue('#paid_date'), ''); await save(); await shot('saved-phone-dark');
	await theme('light'); await page.goto(`${base}/add`); await page.waitForLoadState('networkidle'); await shot('add-phone-light');
	await open(file('eu.pdf', 'eu'), /confirm|Ready/);
	await shot('review-phone-light');
	await page.getByRole('button', { name: 'Edit details' }).click(); await page.locator('#total-note button').click();
	await page.waitForTimeout(500); assert.ok((await state('dialog')).seen && (await state('dialog')).zoom > 200); await shot('read-from-phone-light');
	await page.getByRole('button', { name: 'Close' }).click(); await page.getByRole('button', { name: 'Hide details' }).click();
	await page.setViewportSize({ width: 320, height: 640 }); await fits('review at 320 px'); await size(1280, 900);
	await page.locator('aside img').first().evaluate((img) => { img.loading = 'eager'; return img.decode(); }); await shot('review-eu-light');
	assert.match(await page.textContent('.entry'), /to pay and the same to deduct, so it cancels out/);
	done('on a phone: camera, review, document, details and saving, in both themes');

	// With the keyboard only
	const press = async (id, key) => {
		for (let i = 0; i < 60; i++) {
			const [here, visible] = await page.evaluate(() => {
				const e = document.activeElement, s = getComputedStyle(e.closest('.sides label') ?? e);
				return [e.id || e.textContent.trim(), s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2];
			});
			if (here === id) { assert.ok(visible, `no visible focus on ${id}`); await page.keyboard.press(key); return; }
			await page.keyboard.press('Tab');
		}
		assert.fail(`the keyboard can't reach ${id}`);
	};
	while (await page.locator('.ask .yes').count()) await press((await page.locator('.ask .yes').last().textContent()).trim(), 'Enter');
	await press('category', 'S');
	assert.equal(await page.inputValue('#category'), 'software');
	await press('Save and erase the document', 'Enter');
	await page.getByText('Entry saved, document erased.').waitFor();
	assert.equal(inMemory(), 0);
	done('a review can be done with the keyboard only');

	for (const name of ['light', 'dark']) {
		await theme(name); await shot(`settings-${name}`);
		await page.click('text=Extraction quality'); await page.waitForURL(/quality$/); await page.locator('.types section').first().waitFor(); await shot(`quality-${name}`);
	}
	assert.match(await page.textContent('.types'), /Peppol XML.*PDF.*Photos and scans/s);
	await size(390, 844); await fits('quality'); await shot('quality-phone'); await page.goto(`${base}/settings`); await fits('settings'); await shot('settings-phone');
	await size(1280, 770);
	await page.goto(base); await page.getByText('Kept this quarter, after VAT').waitFor();
	done('settings and the quality page');
	await theme('light'); await page.goto(base);
}
