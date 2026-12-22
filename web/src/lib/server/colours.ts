import type { Theme } from '#lib/theme.ts';
import tokens from '#lib/tokens.css?raw';

/** The value of a token, for the browser itself: it can't read the app's styles for a tab icon or a phone's status bar. */
export function colour(theme: Theme, name: string): string {
	const block = tokens.slice(tokens.indexOf(`'${theme}'`));
	return new RegExp(`--${name}: (#\\w+)`).exec(block)![1];
}
