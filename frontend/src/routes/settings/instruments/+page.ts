import { get } from '#lib/api.js';
import type { SettingsInstruments } from '#lib/types.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends('api:settings:instruments');
	const instruments = await get<SettingsInstruments>(fetch, '/api/settings/instruments');
	return { instruments };
};
