import type { BuildInfo } from './types.js';

const SEPARATOR = ' · ';
const SHORT_SHA = 7;
const HEX_SHA = /^[0-9a-f]{4,40}$/i;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

function formatVersion(raw: string | null | undefined): string | null {
	const cleaned = raw?.trim() ?? '';
	if (!cleaned) return null;
	return /^v/i.test(cleaned) ? `v${cleaned.slice(1)}` : `v${cleaned}`;
}

function formatSha(raw: string | null | undefined): string | null {
	const cleaned = raw?.trim() ?? '';
	if (!cleaned || !HEX_SHA.test(cleaned)) return null;
	return cleaned.slice(0, SHORT_SHA).toLowerCase();
}

function formatDate(raw: string | null | undefined): string | null {
	const cleaned = raw?.trim() ?? '';
	if (!cleaned || !ISO_DAY.test(cleaned)) return null;
	const parsed = new Date(`${cleaned}T00:00:00Z`);
	if (Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== cleaned) {
		return null;
	}
	return cleaned;
}

/**
 * Format app build metadata as a compact label (e.g. `v0.1.0 · ccfa0c1 · 2026-11-30`),
 * omitting any missing or malformed parts.
 */
export function formatBuildLabel(
	info: BuildInfo | null | undefined,
	fallbackDate?: string | null
): string {
	const version = formatVersion(info?.version);
	const sha = formatSha(info?.sha);
	const date = formatDate(info?.date) ?? formatDate(fallbackDate);
	return [version, sha, date].filter((part): part is string => part !== null).join(SEPARATOR);
}
