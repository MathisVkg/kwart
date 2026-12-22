import type { SubmitFunction } from '$app/forms';

/** For `use:enhance`: the page stays where it is, with the period and the filters in its address, instead of going to the address of the action. */
export const stay: SubmitFunction = () => ({ update }) => update({ reset: false, navigate: false, refreshAll: true });
