// Rules of CLAUDE.md that can be checked in the source: no text in components, no colour outside the tokens.
import assert from 'node:assert/strict';
import { globSync, readFileSync, statSync } from 'node:fs';
import { test } from 'node:test';

const root = new URL('../../web/', import.meta.url);
const isFile = (f) => statSync(new URL(f.replaceAll('\\', '/'), root)).isFile();
const files = globSync('{src/**/*,server.js,static/**/*}', { cwd: root }).filter((f) => /\.(svelte|ts|js|css|html|svg|json)$/.test(f) && isFile(f));
const read = (file) => readFileSync(new URL(file.replaceAll('\\', '/'), root), 'utf8');

test('colours come from the tokens', () => {
	assert.ok(files.length > 25);
	for (const file of files.filter((f) => !f.endsWith('tokens.css'))) {
		const found = read(file).match(/(?<!['"(])#[0-9a-f]{3,8}\b(?!\w)|\b(?:rgba?|hsla?|oklch|oklab)\(|(?<=(?:color|background|fill|stroke): ?)(?:white|black|red|gray|grey|blue)\b/gi);
		assert.equal(found, null, `${file}: ${found}`);
	}
});
test('no text in components', () => {
	for (const file of files.filter((f) => f.endsWith('.svelte'))) {
		let markup = read(file).replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<!--[\s\S]*?-->/g, '');
		assert.doesNotMatch(markup, /\s(?:label|title|alt|placeholder|aria-label|help)="[^"{]*[a-z]/i, file);
		while (/\{[^{}]*\}/.test(markup)) markup = markup.replace(/\{[^{}]*\}/g, '');
		const text = markup.replace(/<[^>]*>/g, ' ').trim();
		assert.doesNotMatch(text, /[a-z]/i, `${file}: ${text.trim()}`);
	}
});
test('nothing is loaded from another site', () => {
	for (const file of files) assert.doesNotMatch(read(file).replaceAll('http://www.w3.org/2000/svg', ''), /url\(['"]?https?:|(?:src|href)=["']https?:/, file);
});
