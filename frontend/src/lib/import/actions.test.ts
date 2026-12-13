import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	addSuggestedRule,
	createImportCategory,
	discardManyStatements,
	discardStatement,
	lookUpMaturities,
	resolveImportMetadata,
	saveOrCommitStaged,
	uploadStatements
} from './actions.js';

function jsonResponse(body: unknown, status = 200) {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' }
	});
}

afterEach(() => {
	vi.restoreAllMocks();
});

describe('import API actions', () => {
	it('uploads multiple files via FormData with owner and CSRF token', async () => {
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(jsonResponse({ notice: 'Staged 2 files.', errors: [] }));

		const files = [new File(['a'], 'jan.csv'), new File(['b'], 'feb.csv')];
		const result = await uploadStatements('Anna', files, 'tok-upload');

		expect(result.ok).toBe(true);
		expect(result.sent.notice).toBe('Staged 2 files.');
		const [url, init] = fetchSpy.mock.calls[0]!;
		expect(url).toBe('/api/import');
		expect(init?.method).toBe('POST');
		expect(init?.headers).toEqual({ 'x-token': 'tok-upload' });
		const form = init?.body as FormData;
		expect(form).toBeInstanceOf(FormData);
		expect(form.get('owner')).toBe('Anna');
		expect(form.getAll('file').map((entry) => (entry as File).name)).toEqual([
			'jan.csv',
			'feb.csv'
		]);
	});

	it('posts maturity lookup and metadata resolution payloads to their endpoints', async () => {
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(jsonResponse({ notice: null, errors: [], held: 'held-1' }))
			.mockResolvedValueOnce(jsonResponse({ notice: 'Resolved.', errors: [], held: null }));

		const lookup = await lookUpMaturities('held-1', 'tok-1');
		expect(lookup.ok).toBe(true);
		expect(fetchSpy).toHaveBeenNthCalledWith(
			1,
			'/api/import/maturities',
			expect.objectContaining({
				method: 'POST',
				headers: { 'content-type': 'application/json', 'x-token': 'tok-1' },
				body: JSON.stringify({ held: 'held-1' })
			})
		);

		const resolve = await resolveImportMetadata(
			{ held: 'held-1', maturities: { '912797AA1': '2026-12-15' }, instruments: {} },
			'tok-1'
		);
		expect(resolve.ok).toBe(true);
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/import/resolve',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({
					held: 'held-1',
					maturities: { '912797AA1': '2026-12-15' },
					instruments: {}
				})
			})
		);
	});

	it('discards one statement or many statements (selected ids or all)', async () => {
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(jsonResponse({}))
			.mockResolvedValueOnce(jsonResponse({ discarded: 2 }))
			.mockResolvedValueOnce(jsonResponse({ discarded: 5 }));

		await discardStatement(42, 'tok-d');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			1,
			'/api/statements/42/discard',
			expect.objectContaining({ method: 'POST', body: JSON.stringify({}) })
		);

		await discardManyStatements({ owner: 'Anna', ids: [1, 2] }, 'tok-d');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/import/discard',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({ owner: 'Anna', ids: [1, 2] })
			})
		);

		await discardManyStatements({ owner: 'Anna', all: true }, 'tok-d');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			3,
			'/api/import/discard',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({ owner: 'Anna', all: true })
			})
		);
	});

	it('saves or commits staged choices and adds suggested rules', async () => {
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(
				jsonResponse({ changed: 1, committed: 2, suggestions: [], unoffered: null })
			)
			.mockResolvedValueOnce(jsonResponse({ rule: { id: 'r1' } }));

		const commitRes = await saveOrCommitStaged(
			{
				owner: 'Anna',
				choices: [{ ids: ['tx-1'], category: 'Groceries', rule: true }],
				commit: true,
				file_ids: [7, 8],
				allow_uncategorized: true
			},
			'tok-c'
		);
		expect(commitRes.ok).toBe(true);
		expect(commitRes.sent.committed).toBe(2);
		expect(fetchSpy).toHaveBeenNthCalledWith(
			1,
			'/api/import/categories',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({
					owner: 'Anna',
					choices: [{ ids: ['tx-1'], category: 'Groceries', rule: true }],
					commit: true,
					file_ids: [7, 8],
					allow_uncategorized: true
				})
			})
		);

		const ruleRes = await addSuggestedRule('Anna', 'offer-9', 'tok-c');
		expect(ruleRes.ok).toBe(true);
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/import/rules',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({ owner: 'Anna', id: 'offer-9' })
			})
		);
	});

	it('creates categories with and without new_group and surfaces server errors', async () => {
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(jsonResponse({}))
			.mockResolvedValueOnce(jsonResponse({}))
			.mockResolvedValueOnce(jsonResponse({ errors: ['Category already exists.'] }, 400));

		await createImportCategory('Coffee', 'expense', 'Food', undefined, 'tok-cat');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			1,
			'/api/import/category',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({ name: 'Coffee', side: 'expense', group: 'Food' })
			})
		);

		await createImportCategory('Skiing', 'expense', '', 'Leisure', 'tok-cat');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/import/category',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({
					name: 'Skiing',
					side: 'expense',
					group: '',
					new_group: 'Leisure'
				})
			})
		);

		const failed = await createImportCategory('Coffee', 'expense', 'Food', undefined, 'tok-cat');
		expect(failed.ok).toBe(false);
		expect(failed.status).toBe(400);
		expect(failed.sent.errors).toEqual(['Category already exists.']);
	});
});
