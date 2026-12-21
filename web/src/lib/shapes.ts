/** The logo: three quarters, and one that moved out. */
export const LOGO_VIEW = '0 0 98 98';
export const LOGO_BODY = 'M44 54V11A43 43 0 1 0 87 54Z';
export const LOGO_QUARTER = 'M54 44V1A43 43 0 0 1 97 44Z';

/** The four quarters of a ring around 0,0, clockwise from the top, with a small gap between them. */
export function ringQuarters(outer: number, inner: number, gapDegrees: number): string[] {
	const at = (radius: number, degrees: number) => {
		const angle = ((degrees - 90) * Math.PI) / 180;
		return `${(radius * Math.cos(angle)).toFixed(2)} ${(radius * Math.sin(angle)).toFixed(2)}`;
	};
	return [0, 90, 180, 270].map((start) => {
		const [from, to] = [start + gapDegrees, start + 90 - gapDegrees];
		return `M${at(outer, from)}A${outer} ${outer} 0 0 1 ${at(outer, to)}L${at(inner, to)}A${inner} ${inner} 0 0 0 ${at(inner, from)}Z`;
	});
}
