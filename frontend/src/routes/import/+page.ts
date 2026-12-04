import { get } from '#lib/api.js';
import { whoseImport } from '#lib/import/whose.js';
import type { Staged } from '#lib/types.js';
import { pick } from '#lib/view.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url, depends }) => {
	depends('api:import');
	const staged = await get<Staged>(fetch, '/api/import', pick(url, ['owner']));
	return { staged, whose: whoseImport(url.searchParams.get('owner'), staged) };
};
