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
	const answerAll = async () => {
		for (let i = 0; i < 9 && await page.locator('.ask .yes').count(); i++) await page.click('.ask .yes');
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
	assert.match(await page.textContent('.ask'), /Is it due on 11 November 2026\?.*“30 dagen”/s);
	assert.equal(await page.locator('.document rect').count(), 1);
	await shot('review-dark'); await fits('review');
	const url = page.url();
	await theme('light'); await page.goto(url); await page.locator('.document img').first().evaluate((img) => img.decode()); await shot('review-light');
	await theme('dark'); await page.goto(url);
	await page.waitForLoadState('networkidle');
	await page.getByRole('button', { name: 'Save and erase the document' }).click();
	assert.match(await page.textContent('[role=alert]'), /Still needed: Category/);
	await page.selectOption('#category', 'restaurants');
	assert.notEqual(await page.inputValue('#line-0-deductible'), '');
	await page.selectOption('#category', 'software'); assert.equal(await page.inputValue('#line-0-deductible'), '100');
	await page.selectOption('#vat_treatment', 'exempt'); assert.equal(await page.inputValue('#line-0-deductible'), '0');
	await page.selectOption('#vat_treatment', 'belgium'); await page.selectOption('#category', 'restaurants');
	await page.getByRole('button', { name: 'Save and erase the document' }).click();
	assert.match(await page.textContent('[role=alert]'), /Answer every question first/);
	await page.fill('#total', '1.144,99');
	assert.match(await page.textContent('.entry [role=status]'), /don't add up/); await shot('review-off-dark');
	await page.fill('#total', '1144.05');
	await answerAll(); await save(); await shot('saved-dark');
	assert.equal(await page.getByRole('link', { name: /to confirm/ }).count(), 0);
	assert.equal(inMemory(), 1);   // only the Peppol file is left, and it has no page images
	await page.getByRole('link', { name: 'See the entry' }).click(); await page.waitForURL(/\/entries\/\d+$/);
	assert.match(await page.textContent('.total'), /1\.144,05/); await shot('entry-dark'); await fits('entry');
	done('the question is answered, the entry is saved, and its document is gone from the server');

	// The same file again
	await page.goto(`${base}/add`); await page.waitForLoadState('networkidle');
	await page.setInputFiles('#files', file('catering-copy.pdf', 'again'));
	await page.getByText(/Already entered on/).waitFor(); await shot('duplicate-dark');
	await page.getByRole('button', { name: 'Read it anyway' }).click();
	await page.getByRole('link', { name: /to confirm/ }).click(); await page.waitForURL(/\/add\/\d+$/); await page.waitForLoadState('networkidle');
	assert.equal(await page.inputValue('#category'), 'restaurants');
	await answerAll(); await page.getByRole('button', { name: 'Save and erase the document' }).click();
	assert.match(await page.textContent('[role=alert]'), /already have an entry/); await shot('review-duplicate-dark');
	await page.getByRole('button', { name: 'Discard' }).click(); await page.getByText('Document erased. Nothing was saved.').waitFor();
	done('the same file again is recognised, the supplier is remembered, and discarding erases it');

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
	await page.keyboard.press('Escape'); assert.equal(await page.locator('dialog[open]').count(), 0);
	await page.getByRole('button', { name: 'Save and erase the document' }).click();
	assert.ok(await page.locator('#category').isVisible());   // the details open where something is missing
	await page.selectOption('#category', 'other'); await fits('phone review, details'); await page.screenshot({ path: shot.path('review-phone-details'), fullPage: true });
	await answerAll(); await save(); await shot('saved-phone-dark');
	await theme('light'); await page.goto(`${base}/add`); await page.waitForLoadState('networkidle'); await shot('add-phone-light');
	await open(file('eu.pdf', 'eu'), /confirm|Ready/);
	await shot('review-phone-light');
	await page.setViewportSize({ width: 320, height: 640 }); await fits('review at 320 px'); await size(1280, 900);
	await page.locator('aside img').first().evaluate((img) => { img.loading = 'eager'; return img.decode(); }); await shot('review-eu-light');
	assert.match(await page.textContent('.entry'), /due and deductible, so it cancels out/);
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
	while (await page.locator('.ask .yes').count()) await press("Yes, that's right", 'Enter');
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
	await page.goto(base); await page.getByRole('heading', { name: 'Entries saved: 4' }).waitFor(); await shot('overview-count');
	done('settings and the quality page');
	await theme('light'); await page.goto(base);
}
