import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Recurring, RecurringPayment } from '#lib/types.js';
import RecurringCard from './Recurring.svelte';
import {
	anyRecurring,
	convertedAmount,
	everyName,
	isNew,
	merchantKey,
	merchantRecurrences,
	monthsBefore,
	priceChange
} from './recurring.js';

afterEach(() => {
	setLanguage('en');
});

const payment = (fields: Partial<RecurringPayment>): RecurringPayment => ({
	id: 't1',
	name: 'Streamio',
	owner: 'Anna',
	account: 'Migros',
	category: 'Digital subscriptions',
	every: 'monthly',
	amount: '12',
	currency: 'CHF',
	previous: null,
	count: 6,
	first: '2026-05-03',
	last: '2026-10-03',
	next: '2026-11-03',
	monthly: '12',
	alone: true,
	...fields
});

describe('the recurring payments of the cash flow', () => {
	it('says whether the price went up or down', () => {
		expect(priceChange(payment({ previous: '10' }))).toBe('up');
		expect(priceChange(payment({ previous: '15.50' }))).toBe('down');
		expect(priceChange(payment({ previous: '12.00' }))).toBeNull();
		expect(priceChange(payment({}))).toBeNull();
	});

	it('calls new what was first paid in the last three months', () => {
		expect(isNew(payment({ first: '2026-08-01' }), '2026-10-31')).toBe(true);
		expect(isNew(payment({ first: '2026-07-31' }), '2026-10-31')).toBe(false);
		expect(isNew(payment({ first: '2026-10-01' }), null)).toBe(false);
		// Three months before the last of May are the last of February, not 3 March.
		expect(isNew(payment({ first: '2026-03-01' }), '2026-05-31')).toBe(true);
		expect(isNew(payment({ first: '2026-02-28' }), '2026-05-31')).toBe(false);
	});

	it('counts months back to the same day, or the last of a shorter month', () => {
		expect(monthsBefore('2026-05-31', 3)).toBe('2026-02-28');
		expect(monthsBefore('2028-05-31', 3)).toBe('2028-02-29');
		expect(monthsBefore('2026-10-25', 2)).toBe('2026-08-25');
		expect(monthsBefore('2026-01-15', 3)).toBe('2025-10-15');
	});

	it('leaves the panel out when nothing is listed, active, stopped, or restorable', () => {
		const dismissed = {
			id: 't2',
			name: 'Trattoria',
			owner: 'Anna',
			account: 'Migros',
			every: 'monthly' as const,
			dismissed_at: '2026-10-30'
		};
		const list = (fields: Partial<Recurring>): Recurring => ({
			currency: 'CHF',
			through: '2026-10-31',
			monthly: '0',
			active: [],
			ended: [],
			dismissed: [],
			errors: [],
			...fields
		});
		expect(anyRecurring(list({}))).toBe(false);
		expect(anyRecurring(list({ through: null }))).toBe(false);
		expect(anyRecurring(list({ active: [payment({})] }))).toBe(true);
		expect(anyRecurring(list({ ended: [payment({})] }))).toBe(true);
		expect(anyRecurring(list({ dismissed: [dismissed] }), false)).toBe(true);
		expect(anyRecurring(list({ dismissed: [dismissed] }), true)).toBe(false);
	});

	it('names the pace', () => {
		expect(everyName('monthly')).toBe('a month');
		expect(everyName('yearly')).toBe('a year');
		setLanguage('it');
		try {
			expect(everyName('monthly')).toBe('al mese');
			expect(everyName('yearly')).toBe('all’anno');
		} finally {
			setLanguage('en');
		}
	});

	it('matches top payees to recurring cadences case-insensitively with active and monthly precedence', () => {
		const list: Recurring = {
			currency: 'CHF',
			through: '2026-10-31',
			monthly: '100',
			active: [
				payment({ id: 'a1', name: 'Streamio', every: 'monthly' }),
				payment({ id: 'a2', name: 'Cloud Drive', every: 'yearly' }),
				payment({ id: 'a3', name: 'Gym Club', every: 'yearly' }),
				payment({ id: 'a4', name: '  gym club ', every: 'monthly' })
			],
			ended: [
				// Ended monthly must not override active yearly for the same merchant.
				payment({ id: 'e1', name: 'CLOUD DRIVE', every: 'monthly' }),
				payment({ id: 'e2', name: 'Old News', every: 'yearly' }),
				payment({ id: 'e3', name: 'old news', every: 'monthly' }),
				payment({ id: 'e4', name: 'Past Annual', every: 'yearly' })
			],
			dismissed: [
				{
					id: 'd1',
					name: 'Coffee Corner',
					owner: 'Anna',
					account: 'Migros',
					every: 'monthly',
					dismissed_at: '2026-10-01'
				}
			],
			errors: []
		};

		expect(merchantKey('  Streamio  ')).toBe('streamio');
		const map = merchantRecurrences(list);
		expect(map.get(merchantKey('STREAMIO'))).toBe('monthly');
		expect(map.get(merchantKey('Cloud Drive'))).toBe('yearly');
		expect(map.get(merchantKey('Gym Club'))).toBe('monthly');
		expect(map.get(merchantKey('Old News'))).toBe('monthly');
		expect(map.get(merchantKey('Past Annual'))).toBe('yearly');
		expect(map.has(merchantKey('Coffee Corner'))).toBe(false);
		expect(map.has(merchantKey('Unknown'))).toBe(false);
	});

	it('returns converted amounts only when the payment currency differs and a rate exists', () => {
		expect(convertedAmount(payment({ currency: 'CHF', converted: '12.00' }), 'CHF')).toBeNull();
		expect(convertedAmount(payment({ currency: ' chf ', converted: '12.00' }), 'CHF')).toBeNull();
		expect(
			convertedAmount(
				payment({
					currency: 'USD',
					every: 'monthly',
					amount: '10',
					monthly: '9.20',
					converted: '9.20'
				}),
				'CHF'
			)
		).toBe('9.20');
		expect(
			convertedAmount(
				payment({
					currency: 'USD',
					every: 'yearly',
					amount: '120',
					monthly: '9.20',
					converted: '110.40'
				}),
				'CHF'
			)
		).toBe('110.40');
		expect(
			convertedAmount(payment({ currency: 'USD', monthly: null, converted: null }), 'CHF')
		).toBeNull();
		// Fallback when `converted` is omitted: monthly falls back to `monthly`, yearly stays null.
		expect(
			convertedAmount(
				payment({ currency: 'USD', every: 'monthly', monthly: '9.20', converted: undefined }),
				'CHF'
			)
		).toBe('9.20');
		expect(
			convertedAmount(
				payment({ currency: 'USD', every: 'yearly', monthly: '9.20', converted: undefined }),
				'CHF'
			)
		).toBeNull();
	});
});

describe('Recurring.svelte rendering and layout', () => {
	const makeList = (fields: Partial<Recurring> = {}): Recurring => ({
		currency: 'CHF',
		through: '2026-10-31',
		monthly: '450.00',
		active: [
			payment({
				id: 't1',
				name: 'Streamio',
				every: 'monthly',
				amount: '12.00',
				currency: 'CHF',
				converted: '12.00',
				category: 'Digital subscriptions'
			}),
			payment({
				id: 't2',
				name: 'Cloud Vault',
				every: 'yearly',
				amount: '120.00',
				currency: 'USD',
				monthly: '9.20',
				converted: '110.40',
				previous: '100.00',
				category: null
			})
		],
		ended: [],
		dismissed: [
			{
				id: 'd1',
				name: 'Old News',
				owner: 'Anna',
				account: 'Migros',
				every: 'monthly',
				dismissed_at: '2026-10-15'
			}
		],
		errors: [],
		...fields
	});

	const transactions = (changes: Record<string, string>) =>
		`/transactions?${new URLSearchParams(changes)}`;

	it('omits the panel subtitle, simplifies the monthly total, and reuses CadenceChip in EN and IT', () => {
		const { body: enBody } = render(RecurringCard, {
			props: {
				recurring: makeList(),
				transactions,
				ondismiss: async () => {},
				onrestore: async () => {}
			}
		});

		expect(enBody).toContain('Recurring and subscriptions');
		expect(enBody).not.toContain('Paid at a steady pace, as of the last statement.');
		expect(enBody).not.toContain('a month together');
		expect(enBody).toContain('/ month');
		expect(enBody).toContain('border-brand/20 bg-brand-soft');
		expect(enBody).toContain('Monthly');
		expect(enBody).toContain('Yearly');

		setLanguage('it');
		const { body: itBody } = render(RecurringCard, {
			props: {
				recurring: makeList(),
				transactions,
				ondismiss: async () => {},
				onrestore: async () => {}
			}
		});

		expect(itBody).toContain('Spese ricorrenti e abbonamenti');
		expect(itBody).not.toContain('Pagati con cadenza regolare');
		expect(itBody).not.toContain('al mese in totale');
		expect(itBody).toContain('/ mese');
		expect(itBody).toContain('Mensile');
		expect(itBody).toContain('Annuale');
	});

	it('places date before CadenceChip and optional category pill for consistent vertical alignment', () => {
		const { body } = render(RecurringCard, {
			props: { recurring: makeList(), transactions }
		});

		const streamioIndex = body.indexOf('Streamio');
		const nextDueIndex = body.indexOf('next 3 Nov', streamioIndex);
		const monthlyChipIndex = body.indexOf('Monthly', nextDueIndex);
		const categoryPillIndex = body.indexOf('Digital subscriptions', monthlyChipIndex);
		expect(nextDueIndex).toBeGreaterThan(streamioIndex);
		expect(monthlyChipIndex).toBeGreaterThan(nextDueIndex);
		expect(categoryPillIndex).toBeGreaterThan(monthlyChipIndex);
	});

	it('renders native amount plus subtle converted equivalent only when currency differs and rate exists', () => {
		const data = makeList({
			currency: 'CHF',
			active: [
				payment({
					id: 'same',
					name: 'Local Gym',
					amount: '80.00',
					currency: 'CHF',
					converted: '80.00'
				}),
				payment({
					id: 'foreign',
					name: 'Cloud Vault',
					every: 'yearly',
					amount: '120.00',
					currency: 'USD',
					monthly: '9.20',
					converted: '110.40',
					previous: '100.00'
				}),
				payment({
					id: 'missing',
					name: 'Tokyo Mag',
					every: 'monthly',
					amount: '1000',
					currency: 'JPY',
					monthly: null,
					converted: null
				})
			]
		});
		const { body } = render(RecurringCard, { props: { recurring: data, transactions } });

		// Exactly one `≈` for the convertible foreign-currency item; omitted on same currency and missing rate.
		expect(body.match(/≈/g)?.length).toBe(1);
		expect(body).toContain('120');
		expect(body).toContain('$');
		expect(body).toContain('110');
		expect(body).toContain('Fr.');
		expect(body).toContain('▲');
		expect(body).toContain('from');
		expect(body).toContain('100');
	});

	it('renders a DropdownMenu overflow trigger outside the link when writable and hides it when readOnly', () => {
		const writable = render(RecurringCard, {
			props: {
				recurring: makeList(),
				transactions,
				readOnly: false,
				ondismiss: async () => {},
				onrestore: async () => {}
			}
		}).body;

		expect(writable).toContain('aria-label="Actions for Streamio"');
		expect(writable).toContain('aria-haspopup="menu"');
		expect(writable).toContain('Show the 1 dismissed');
		const linkEnd = writable.indexOf('</a>');
		const triggerStart = writable.indexOf('aria-label="Actions for Streamio"');
		expect(linkEnd).toBeGreaterThan(-1);
		expect(triggerStart).toBeGreaterThan(linkEnd);

		const readOnly = render(RecurringCard, {
			props: {
				recurring: makeList(),
				transactions,
				readOnly: true,
				ondismiss: async () => {},
				onrestore: async () => {}
			}
		}).body;

		expect(readOnly).not.toContain('aria-label="Actions for Streamio"');
		expect(readOnly).not.toContain('aria-haspopup="menu"');
		expect(readOnly).not.toContain('Show the 1 dismissed');
	});

	it('switches between full-width structured table columns and compact paired layout', () => {
		const fullWidth = render(RecurringCard, {
			props: { recurring: makeList(), transactions, compact: false }
		}).body;
		expect(fullWidth).toContain('Next due');
		expect(fullWidth).toContain('Cadence');
		expect(fullWidth).toContain(
			'md:grid-cols-[minmax(0,1fr)_9.5rem_5.5rem_minmax(6rem,9.5rem)_8rem]'
		);
		expect(fullWidth).toContain('md:contents');
		expect(fullWidth).toContain('text-figure');
		expect(fullWidth).toContain('border-t border-line pt-3');

		const compact = render(RecurringCard, {
			props: { recurring: makeList(), transactions, compact: true }
		}).body;
		expect(compact).not.toContain('Next due');
		expect(compact).toContain('min-w-28');
	});

	it('renders left-aligned KPI under the title (no Panel actions KPI) and handles missing FX rates as body copy', () => {
		const recurringSource = readFileSync(new URL('./Recurring.svelte', import.meta.url), 'utf8');
		expect(recurringSource).not.toContain('{#snippet actions()}');
		expect(recurringSource).toContain('class="flex flex-col"');

		const missingRate = render(RecurringCard, {
			props: { recurring: makeList({ monthly: null }), transactions }
		}).body;
		expect(missingRate).toContain('What they cost a month together needs the missing rate.');
		expect(missingRate).not.toContain('/ month');
	});

	it('renders canonical owner badges only in Household mode (showOwner=true)', () => {
		const householdList = makeList({
			active: [
				payment({ id: 'a1', name: 'Spotify', owner: 'Anna', amount: '12.00' }),
				payment({ id: 'a2', name: 'Spotify', owner: 'Lukas', amount: '12.00' })
			]
		});
		const people = [{ name: 'Anna' }, { name: 'Lukas' }];

		const household = render(RecurringCard, {
			props: { recurring: householdList, transactions, people, showOwner: true, compact: true }
		}).body;
		expect(household).toContain('data-recurring-owner="Anna"');
		expect(household).toContain('data-recurring-owner="Lukas"');
		expect(household).toContain('background: var(--data-1)');
		expect(household).toContain('background: var(--data-2)');

		const singleOwner = render(RecurringCard, {
			props: { recurring: householdList, transactions, people, showOwner: false, compact: false }
		}).body;
		expect(singleOwner).not.toContain('data-recurring-owner=');
	});

	it('wires aligned side-by-side Recurring + WhoPaid layout and owner props in Cash Flow page', () => {
		const pageSource = readFileSync(
			new URL('../../routes/cashflow/+page.svelte', import.meta.url),
			'utf8'
		);
		const whoPaidSource = readFileSync(new URL('./WhoPaid.svelte', import.meta.url), 'utf8');
		expect(pageSource).toContain("showRecurring && showWhoPaid && 'lg:grid-cols-2'");
		expect(pageSource).not.toContain('lg:items-start');
		expect(pageSource).toContain('compact={showWhoPaid}');
		expect(pageSource).toContain('people={data.session.people}');
		expect(pageSource).toContain('showOwner={data.session.people.length > 1 && !owner}');
		expect(whoPaidSource).toContain('class="flex flex-col"');
	});

	it('includes category in the transactions link when present and omits it when null', () => {
		const { body } = render(RecurringCard, {
			props: { recurring: makeList(), transactions }
		});

		expect(body).toContain(
			'href="/transactions?merchant=Streamio&amp;account=Migros&amp;owner=Anna&amp;category=Digital+subscriptions"'
		);
		expect(body).toContain(
			'href="/transactions?merchant=Cloud+Vault&amp;account=Migros&amp;owner=Anna"'
		);
	});
});
