import { redirect } from '@sveltejs/kit';
import { resolve } from '$app/paths';
import { pick } from '#lib/view.js';
import type { PageLoad } from './$types';

export const load: PageLoad = ({ url }) => {
	const query = pick(url, ['currency', 'range']).toString();
	redirect(307, resolve('/settings/appearance') + (query ? `?${query}` : ''));
};
