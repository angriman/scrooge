import { error } from '@sveltejs/kit';
import { describe, expect, it, vi } from 'vitest';
import { stagedFor, whoseImport } from './whose.js';

describe('whoseImport', () => {
	const two = { owners: ['Alba', 'Bruno'], owner: 'Alba' };

	it('follows the person chosen in the header', () => {
		expect(whoseImport('Bruno', { ...two, owner: 'Bruno' })).toBe('Bruno');
		expect(whoseImport('Alba', two)).toBe('Alba');
	});

	it('asks for a person on Household when there are several', () => {
		expect(whoseImport(null, two)).toBeNull();
		expect(whoseImport('', two)).toBeNull();
	});

	it('asks for a person when the header names nobody importable', () => {
		expect(whoseImport('Carla', two)).toBeNull();
	});

	it('takes the only person there is without asking', () => {
		const one = { owners: ['Alba'], owner: 'Alba' };
		expect(whoseImport(null, one)).toBe('Alba');
		expect(whoseImport('Alba', one)).toBe('Alba');
	});
});

describe('stagedFor', () => {
	const draft = (owner: string) => ({ owners: ['Alba', 'Bruno'], owner });

	it('loads the draft of the person the header chose', async () => {
		const load = vi.fn(async (owner: string | null) => draft(owner ?? 'Alba'));
		expect(await stagedFor('Bruno', load)).toEqual({ staged: draft('Bruno'), whose: 'Bruno' });
		expect(load).toHaveBeenCalledWith('Bruno');
	});

	it('asks for a person when the header names someone not imported for', async () => {
		const load = vi.fn(async (owner: string | null) => {
			if (owner === 'Carla') error(400, 'Carla is nobody the config names.');
			return draft('Alba');
		});
		expect(await stagedFor('Carla', load)).toEqual({ staged: draft('Alba'), whose: null });
		expect(load).toHaveBeenLastCalledWith(null);
	});

	it('lets any other failure through', async () => {
		const load = vi.fn(async () => error(500, 'down'));
		await expect(stagedFor('Bruno', load)).rejects.toMatchObject({ status: 500 });
		await expect(
			stagedFor(
				null,
				vi.fn(async () => error(400, 'no'))
			)
		).rejects.toMatchObject({
			status: 400
		});
	});
});
