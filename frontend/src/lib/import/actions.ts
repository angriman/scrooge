import { send } from '#lib/api.js';
import type { Sent } from '#lib/import/choices.js';
import type { ResolvePayload } from '#lib/import/resolve.js';
import type { CategorizeResult, DiscardResult, RuleSuggestion, Upload } from '#lib/types.js';

export interface SaveOrCommitPayload {
	owner: string;
	choices: Sent[];
	commit: boolean;
	file_ids?: number[];
	allow_uncategorized?: boolean;
}

export function uploadStatements(owner: string, files: File[], token: string) {
	const form = new FormData();
	form.set('owner', owner);
	for (const file of files) form.append('file', file);
	return send<Upload>('/api/import', form, token);
}

export function lookUpMaturities(held: string, token: string) {
	return send<Upload>('/api/import/maturities', { held }, token);
}

export function resolveImportMetadata(payload: ResolvePayload, token: string) {
	return send<Upload>('/api/import/resolve', payload, token);
}

export function discardStatement(fileId: number, token: string) {
	return send(`/api/statements/${fileId}/discard`, {}, token);
}

export function discardManyStatements(
	payload: { owner: string; all: true } | { owner: string; ids: number[] },
	token: string
) {
	return send<DiscardResult>('/api/import/discard', payload, token);
}

export function saveOrCommitStaged(
	payload: SaveOrCommitPayload,
	token: string,
	options?: { deferBackground?: boolean }
) {
	const body = options?.deferBackground ? { ...payload, defer_background: true } : payload;
	return send<CategorizeResult>('/api/import/categories', body, token);
}

export function addSuggestedRule(owner: string, id: string, token: string) {
	return send<{ rule?: RuleSuggestion }>('/api/import/rules', { owner, id }, token);
}

export function createImportCategory(
	name: string,
	side: string,
	group: string,
	newGroup: string | undefined,
	token: string
) {
	const payload = {
		name,
		side,
		group,
		...(newGroup !== undefined ? { new_group: newGroup } : {})
	};
	return send('/api/import/category', payload, token);
}
