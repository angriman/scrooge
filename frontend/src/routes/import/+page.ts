import { get } from '#lib/api.js';
import { stagedFor } from '#lib/import/whose.js';
import type { Staged } from '#lib/types.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url, depends }) => {
	depends('api:import');
	return stagedFor(url.searchParams.get('owner'), (owner) =>
		get<Staged>(fetch, '/api/import', new URLSearchParams(owner ? [['owner', owner]] : []))
	);
};
