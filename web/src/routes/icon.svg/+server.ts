import { colour } from '#lib/server/colours.ts';
import { LOGO_BODY, LOGO_QUARTER, LOGO_VIEW } from '#lib/shapes.ts';

// The same on a light and on a dark tab.
const token = (name: string) => colour('dark', name);
const icon = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${LOGO_VIEW}"><path fill="${token('line-strong')}" d="${LOGO_BODY}"/><path fill="${token('accent')}" d="${LOGO_QUARTER}"/></svg>`;

export const GET = () => new Response(icon, { headers: { 'content-type': 'image/svg+xml' } });
