// WCAG AA, in both themes, for every text and background the screens use. Prints the table of the report.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const css = readFileSync(new URL('../../web/src/lib/tokens.css', import.meta.url), 'utf8');
const themes = Object.fromEntries([...css.matchAll(/data-theme='(\w+)'\] \{([^}]*)\}/g)].map(([, name, body]) => [
	name, Object.fromEntries([...body.matchAll(/--([\w-]+): ([^;]+);/g)].map((m) => [m[1], m[2]]))
]));
const luminance = (hex) => {
	const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
	return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].toSorted((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

const TEXT = 4.5, SHAPE = 3;
const pairs = [
	['text', 'bg', TEXT], ['text', 'panel', TEXT], ['text', 'track', TEXT],
	['text-muted', 'bg', TEXT], ['text-muted', 'panel', TEXT], ['text-muted', 'track', TEXT],
	['in-text', 'bg', TEXT], ['in-text', 'panel', TEXT], ['out-text', 'bg', TEXT], ['out-text', 'panel', TEXT],
	['action-text', 'action', TEXT], ['ask-text', 'ask', TEXT], ['ask-paper', 'ask-text', TEXT], ['ask-text', 'out', TEXT],
	['in-text', 'in-soft', TEXT], ['out-text', 'out-soft', TEXT], ['action', 'bg', TEXT], ['action', 'panel', TEXT], ['bg', 'text', TEXT],
	['text', 'track-rest', TEXT], ['line-strong', 'bg', SHAPE], ['line-strong', 'panel', SHAPE], ['in-text', 'track', SHAPE], ['qr-ink', 'qr-paper', TEXT]
];
const value = (theme, name) => { const v = themes[theme][name]; const ref = /var\(--(.+)\)/.exec(v); return ref ? themes[theme][ref[1]] : v; };

test('contrast', () => {
	const failed = [];
	console.log('| Foreground | Background | Needs | Dark | Light |\n|---|---|---:|---:|---:|');
	for (const [front, back, needs] of pairs) {
		const results = ['dark', 'light'].map((theme) => {
			const ratio = contrast(value(theme, front), value(theme, back));
			if (ratio < needs) failed.push(`${front} on ${back}, ${theme}: ${ratio.toFixed(2)}`);
			return ratio.toFixed(2);
		});
		console.log(`| \`${front}\` | \`${back}\` | ${needs} | ${results.join(' | ')} |`);
	}
	assert.deepEqual(failed, []);
});
