import { get } from '#lib/api.js';
import { applyAssetPalette } from '#lib/design/palettes.js';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Session } from '#lib/types.js';
import type { LayoutLoad } from './$types';

// Nothing is rendered on a server: Python serves the built page, and the data comes from /api.
export const ssr = false;
export const prerender = false;

export const load: LayoutLoad = async ({ fetch }) => {
	const session = await get<Session>(fetch, '/api/session');
	setLanguage(session.language);
	setCurrencyDisplay(session.ui.currency_display);
	applyAssetPalette(session.ui.asset_palette, session.ui.asset_colors);
	return { session };
};
