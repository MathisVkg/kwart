import tokens from '#lib/tokens.css?raw';
import { LOGO_BODY, LOGO_QUARTER, LOGO_VIEW } from '#lib/shapes.ts';

// A browser tab can't read the app's colours, so the icon takes them from the tokens here.
const token = (name: string) => new RegExp(`--${name}: (#\\w+)`).exec(tokens)![1];
const icon = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${LOGO_VIEW}"><path fill="${token('line-strong')}" d="${LOGO_BODY}"/><path fill="${token('out')}" d="${LOGO_QUARTER}"/></svg>`;

export const GET = () => new Response(icon, { headers: { 'content-type': 'image/svg+xml' } });
