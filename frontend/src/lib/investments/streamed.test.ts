import { error, redirect } from '@sveltejs/kit';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import { follow, streamed, withCompareFallback, type Settled } from './streamed.js';

afterEach(() => {
	setLanguage('en');
});

function refused(status: number, message: string): unknown {
	try {
		error(status, message);
	} catch (failure: unknown) {
		return failure;
	}
	throw new Error('error() did not throw');
}

function signedOut(location: string): unknown {
	try {
		redirect(303, location);
	} catch (failure: unknown) {
		return failure;
	}
	throw new Error('redirect() did not throw');
}

function flushMicrotasks(): Promise<void> {
	return new Promise((resolve) => setTimeout(resolve, 0));
}

describe('withCompareFallback', () => {
	it('asks once with the benchmarks when they are accepted', async () => {
		const request = vi.fn(async (compare: string | null) => `sent ${compare}`);
		await expect(withCompareFallback(request, 'sp500|VT', false)).resolves.toEqual({
			value: 'sent sp500|VT',
			compare: 'sp500|VT'
		});
		expect(request.mock.calls).toEqual([['sp500|VT']]);
	});

	it('asks again without saved benchmarks the API refuses with 400', async () => {
		const request = vi.fn(async (compare: string | null) => {
			if (compare) throw refused(400, 'Unknown benchmark: REMOVED.');
			return 'sent without';
		});
		await expect(withCompareFallback(request, 'REMOVED', false)).resolves.toEqual({
			value: 'sent without',
			compare: null
		});
		expect(request.mock.calls).toEqual([['REMOVED'], [null]]);
	});

	it('keeps the refusal of benchmarks named in the address', async () => {
		const request = vi.fn(async () => {
			throw refused(400, 'Unknown benchmark: UNKNOWN.');
		});
		await expect(withCompareFallback(request, 'UNKNOWN', true)).rejects.toMatchObject({
			status: 400
		});
		expect(request).toHaveBeenCalledTimes(1);
	});

	it('keeps refusals other than 400, and a 400 asked without benchmarks', async () => {
		const failing = vi.fn(async () => {
			throw refused(500, 'Broken.');
		});
		await expect(withCompareFallback(failing, 'sp500', false)).rejects.toMatchObject({
			status: 500
		});
		expect(failing).toHaveBeenCalledTimes(1);

		const plain = vi.fn(async () => {
			throw refused(400, 'Bad range.');
		});
		await expect(withCompareFallback(plain, null, false)).rejects.toMatchObject({ status: 400 });
		expect(plain).toHaveBeenCalledTimes(1);
	});

	it('passes on a refusal of the second request too', async () => {
		const request = vi.fn(async (compare: string | null) => {
			throw refused(compare ? 400 : 503, compare ? 'Unknown.' : 'Unavailable.');
		});
		await expect(withCompareFallback(request, 'REMOVED', false)).rejects.toMatchObject({
			status: 503
		});
		expect(request).toHaveBeenCalledTimes(2);
	});
});

describe('streamed', () => {
	it('returns the same promise, already handled, so an early refusal is not reported', async () => {
		const unhandled = vi.fn();
		process.on('unhandledRejection', unhandled);
		try {
			const source = Promise.reject(refused(500, 'Broken.'));
			expect(streamed(source)).toBe(source);
			await flushMicrotasks();
			expect(unhandled).not.toHaveBeenCalled();
			await expect(source).rejects.toMatchObject({ status: 500 });
		} finally {
			process.off('unhandledRejection', unhandled);
		}
	});
});

describe('follow', () => {
	it('hands over the value with its source', async () => {
		const source = Promise.resolve(42);
		const onsettle = vi.fn<(settled: Settled<number>) => void>();
		const onredirect = vi.fn();
		follow(source, () => 'The answer', onsettle, onredirect);
		await flushMicrotasks();
		expect(onsettle).toHaveBeenCalledWith({ source, value: 42, error: null });
		expect(onredirect).not.toHaveBeenCalled();
	});

	it('says why a refused source is not known', async () => {
		const source = streamed(Promise.reject(refused(400, 'Unknown benchmark: UNKNOWN.')));
		const onsettle = vi.fn<(settled: Settled<number>) => void>();
		follow(source, () => 'Portfolio performance', onsettle, vi.fn());
		await flushMicrotasks();
		expect(onsettle).toHaveBeenCalledWith({
			source,
			value: null,
			error: 'Portfolio performance is not known: Unknown benchmark: UNKNOWN.'
		});
	});

	it('says the server could not be reached for other failures', async () => {
		const source = streamed(Promise.reject(new TypeError('Failed to fetch')));
		const onsettle = vi.fn<(settled: Settled<number>) => void>();
		follow(source, () => 'Portfolio performance', onsettle, vi.fn());
		await flushMicrotasks();
		expect(onsettle.mock.calls[0][0].error).toMatch(/^Portfolio performance is not known: /);
		expect(onsettle.mock.calls[0][0].value).toBeNull();
	});

	it('sends a signed-out refusal to the sign-in page instead', async () => {
		const source = streamed(Promise.reject(signedOut('/login?next=%2Fapp%2Finvestments')));
		const onsettle = vi.fn();
		const onredirect = vi.fn();
		follow(source, () => 'Portfolio performance', onsettle, onredirect);
		await flushMicrotasks();
		expect(onredirect).toHaveBeenCalledWith('/login?next=%2Fapp%2Finvestments');
		expect(onsettle).not.toHaveBeenCalled();
	});

	it('stays silent once stopped, however the source settles', async () => {
		let resolve!: (value: number) => void;
		const kept = new Promise<number>((done) => (resolve = done));
		let reject!: (reason: unknown) => void;
		const dropped = streamed(new Promise<number>((_, fail) => (reject = fail)));
		const onsettle = vi.fn();
		const onredirect = vi.fn();
		follow(kept, () => 'A', onsettle, onredirect)();
		follow(dropped, () => 'B', onsettle, onredirect)();
		resolve(1);
		reject(signedOut('/login'));
		await flushMicrotasks();
		expect(onsettle).not.toHaveBeenCalled();
		expect(onredirect).not.toHaveBeenCalled();
	});
});
