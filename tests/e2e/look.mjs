// What a screen must be, wherever it is looked at: runs in the page itself and gives what is wrong with it.
export function look() {
	const wrong = [];
	const main = document.querySelector('main') ?? document.body;
	const name = (e) => `${e.localName}.${e.getAttribute('class') ?? ''} "${e.textContent.trim().replace(/\s+/g, ' ').slice(0, 40)}"`;
	const dialog = document.querySelector('dialog[open]');
	const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
	const rgb = (colour) => { canvas.clearRect(0, 0, 1, 1); canvas.fillStyle = colour; canvas.fillRect(0, 0, 1, 1); return [...canvas.getImageData(0, 0, 1, 1).data]; };
	const light = (c) => { const [r, g, b] = c.map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
	const contrast = (a, b) => { const [x, y] = [light(a), light(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
	const behind = (e) => { for (; e; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c[3] > 250) return c; } return rgb(getComputedStyle(document.documentElement).backgroundColor); };
	const visible = (e) => e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !e.closest('.visually-hidden, .skip, .pages, #svelte-announcer');

	if (document.documentElement.scrollWidth > innerWidth) for (const e of main.querySelectorAll('*')) if (e.getBoundingClientRect().right > innerWidth + 1) wrong.push(`sideways: ${name(e)}`);

	// Text: contrast with what is really behind it, not cut off, and not on top of other text
	const words = [];
	const walk = document.createTreeWalker(dialog ?? document.body, NodeFilter.SHOW_TEXT);
	for (let node; (node = walk.nextNode());) {
		const e = node.parentElement;
		if (!node.textContent.trim() || !e || e.closest('script, style, noscript, option, svg') || !visible(e)) continue;
		const style = getComputedStyle(e), range = document.createRange(); range.selectNodeContents(node);
		const rects = [...range.getClientRects()].filter((r) => r.width > 2 && r.height > 2);
		if (!rects.length) continue;
		const ratio = contrast(rgb(style.color), behind(e));
		if (ratio < 4.5 && !e.closest(':disabled, [aria-disabled=true]')) wrong.push(`contrast ${ratio.toFixed(2)}: ${name(e)}`);
		if (['hidden', 'clip'].includes(style.overflowX) && e.scrollWidth > e.clientWidth + 1) wrong.push(`cut off: ${name(e)}`);
		if (main.contains(e) && !e.closest('dialog, #contacts, .actions-bar') && getComputedStyle(e).position !== 'fixed') words.push(...rects.map((r) => ({ r, e })));
	}
	for (let i = 0; i < words.length; i++) for (let j = i + 1; j < words.length && j < i + 60; j++) {
		const [a, b] = [words[i].r, words[j].r];
		const [w, h] = [Math.min(a.right, b.right) - Math.max(a.left, b.left), Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)];
		if (w > 2 && h > Math.min(a.height, b.height) * 0.45) wrong.push(`on top of each other: ${name(words[i].e)} and ${name(words[j].e)}`);
	}

	// One filled button, and coloured surfaces only where spec 7.2 has them
	const token = (one) => rgb(getComputedStyle(document.documentElement).getPropertyValue(`--${one}`)).join();
	const filled = [...document.querySelectorAll(dialog ? 'dialog[open] *' : 'header *, main *')].filter((e) => !e.closest('svg') && visible(e) && (dialog || !e.closest('dialog')) && rgb(getComputedStyle(e).backgroundColor).join() === token('action'));
	if (filled.length > 1) wrong.push(`${filled.length} filled buttons: ${filled.map(name).join(', ')}`);
	for (const e of (dialog ?? document.body).querySelectorAll('*')) {
		if (e.closest('svg') || !visible(e)) continue;
		const back = rgb(getComputedStyle(e).backgroundColor).join();
		if (back === token('accent') && !e.matches('.button.yes, .button.yes *')) wrong.push(`orange surface: ${name(e)}`);
		if (back !== token('action') && [token('out'), token('out-text'), token('in'), token('in-text')].includes(back)) wrong.push(`coloured surface: ${name(e)}`);
	}
	if ((dialog ?? main).querySelectorAll('.button.yes').length > 1) wrong.push('more than one orange button');
	return wrong;
}
