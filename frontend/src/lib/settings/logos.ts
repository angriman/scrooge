// Pure helpers for Settings -> Logos.

import { t } from '#lib/i18n/index.svelte.js';

/** Localized status line after a bulk missing-logo fetch, or null when nothing was tried. */
export function logosFetchStatus(fetchedCount: number, notFoundCount: number): string | null {
	if (fetchedCount > 0 && notFoundCount > 0) {
		const fetched =
			fetchedCount === 1
				? t('settings.logosFetchedPartOne')
				: t('settings.logosFetchedPartMany', { count: fetchedCount });
		const notFound =
			notFoundCount === 1
				? t('settings.logosNotFoundPartOne')
				: t('settings.logosNotFoundPartMany', { count: notFoundCount });
		return t('settings.logosFetchedPartial', { fetched, notFound });
	}
	if (fetchedCount > 0) {
		return fetchedCount === 1
			? t('settings.logosFetchedOne')
			: t('settings.logosFetchedMany', { count: fetchedCount });
	}
	if (notFoundCount > 0) {
		return notFoundCount === 1
			? t('settings.logosFetchedNoneOne')
			: t('settings.logosFetchedNone', { notFound: notFoundCount });
	}
	return null;
}
