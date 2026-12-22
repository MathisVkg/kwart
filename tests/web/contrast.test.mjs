// The colours of spec 7.2: every token in both themes, nothing else in the screens, and WCAG AA for each pair that is used. Prints the table of the report.
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

const SRC = new URL('../../web/src/', import.meta.url);
const read = (name) => readFileSync(new URL(name, SRC), 'utf8');
const files = readdirSync(SRC, { recursive: true }).map((name) => name.replaceAll('\\', '/')).filter((name) => /\.(svelte|css|ts|html)$/.test(name) && name !== 'lib/tokens.css');
const TOKENS = ['bg', 'panel', 'line', 'line-strong', 'text', 'text-muted', 'track', 'selected', 'action', 'action-text', 'in', 'in-text', 'in-dim',
	'out', 'out-text', 'accent', 'accent-text', 'accent-dim', 'on-accent'];
const COLOUR = /^(?:-webkit-text-fill-color|(?:.+-)?color|background|border(?:-(?:top|right|bottom|left|block|inline)(?:-(?:start|end))?)?|outline|fill|stroke|box-shadow|text-shadow|text-decoration)$/;
const NAMED = /\b(?:white|black|red|green|blue|orange|yellow|gr[ae]y|silver|gold|pink|purple|brown|beige|canvas|canvastext|highlight|mark)\b/i;

const css = read('lib/tokens.css');
const themes = Object.fromEntries([...css.matchAll(/data-theme='(\w+)'\] \{([^}]*)\}/g)].map(([, name, body]) => [
	name, Object.fromEntries([...body.matchAll(/--([\w-]+): ([^;]+);/g)].map((m) => [m[1], m[2]]))
]));
const luminance = (hex) => {
	const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
	return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].toSorted((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

test('every token exists in both themes, and no other', () => {
	assert.deepEqual(Object.keys(themes), ['dark', 'light']);
	for (const theme of Object.values(themes)) {
		assert.deepEqual(Object.keys(theme), TOKENS);
		for (const [name, value] of Object.entries(theme)) assert.match(value, /^#[0-9a-f]{6}$/, name);
	}
});

test('a screen has no colour that is not a token', () => {
	const wrong = [];
	for (const name of files) {
		const text = read(name);
		for (const [hex] of text.matchAll(/(?<![\w&/])#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})\b(?![\w-])/gi)) wrong.push(`${name}: ${hex}`);
		for (const [call] of text.matchAll(/\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\([^)]*\)/g)) wrong.push(`${name}: ${call}`);
		// What a style names: a token, or a property that the same file sets
		const own = new Set([...text.matchAll(/(--[\w-]+):/g)].map((m) => m[1]));
		for (const [, used] of text.matchAll(/var\(--([\w-]+)/g)) if (!TOKENS.includes(used) && !own.has(`--${used}`) && !['icon', 'size', 'header'].includes(used)) wrong.push(`${name}: --${used}`);
		const styles = name.endsWith('.css') ? text : [...text.matchAll(/<style>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join('');
		for (const [, property, value] of styles.matchAll(/([\w-]+):\s*([^;{}]+);/g)) if (COLOUR.test(property) && NAMED.test(value)) wrong.push(`${name}: ${property}: ${value}`);
	}
	assert.deepEqual(wrong, []);
	assert.ok(files.length > 40);
});

const TEXT = 4.5, SHAPE = 3;
const pairs = [
	...['bg', 'panel', 'track'].flatMap((back) => [['text', back, TEXT], ['text-muted', back, TEXT]]),
	...['bg', 'panel'].flatMap((back) => [['in-text', back, TEXT], ['out-text', back, TEXT], ['accent-text', back, TEXT], ['line-strong', back, SHAPE], ['accent-text', back, SHAPE]]),
	['in-text', 'selected', TEXT], ['out-text', 'selected', TEXT], ['action-text', 'action', TEXT], ['on-accent', 'accent', TEXT], ['text', 'accent-dim', SHAPE]   // the ring's label also has an edge in `bg`
];

test('contrast', () => {
	const failed = [];
	console.log('| Foreground | Background | Needs | Dark | Light |\n|---|---|---:|---:|---:|');
	for (const [front, back, needs] of pairs) {
		const results = ['dark', 'light'].map((theme) => {
			const ratio = contrast(themes[theme][front], themes[theme][back]);
			if (ratio < needs) failed.push(`${front} on ${back}, ${theme}: ${ratio.toFixed(2)}`);
			return ratio.toFixed(2);
		});
		console.log(`| \`${front}\` | \`${back}\` | ${needs} | ${results.join(' | ')} |`);
	}
	assert.deepEqual(failed, []);
});
