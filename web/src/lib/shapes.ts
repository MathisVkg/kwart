/** The logo: three quarters, and one that moved out. */
export const LOGO_VIEW = '0 0 98 98';
export const LOGO_BODY = 'M44 54V11A43 43 0 1 0 87 54Z';
export const LOGO_QUARTER = 'M54 44V1A43 43 0 0 1 97 44Z';

/** Quarter 0 to 3 of a ring around 0,0, clockwise from the top, with a small gap on both sides. `filled` is how much of it, from 0 to 1. */
export function ringQuarter(quarter: number, outer: number, inner: number, gapDegrees: number, filled = 1): string {
	const at = (radius: number, degrees: number) => {
		const angle = ((degrees - 90) * Math.PI) / 180;
		return `${(radius * Math.cos(angle)).toFixed(2)} ${(radius * Math.sin(angle)).toFixed(2)}`;
	};
	const from = quarter * 90 + gapDegrees;
	const to = from + (90 - 2 * gapDegrees) * filled;
	return `M${at(outer, from)}A${outer} ${outer} 0 0 1 ${at(outer, to)}L${at(inner, to)}A${inner} ${inner} 0 0 0 ${at(inner, from)}Z`;
}
