export type Theme = 'dark' | 'light';

export const isTheme = (value: unknown): value is Theme => value === 'dark' || value === 'light';
export const otherTheme = (theme: Theme): Theme => (theme === 'dark' ? 'light' : 'dark');
