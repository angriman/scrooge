// Semantic Tailwind text colour classes for signed figures and transaction rows.

import { direction, type Direction } from '#lib/format/number.js';
import type { Amount, Transaction } from '#lib/types.js';

export type DirectionTone = 'text-gain' | 'text-loss' | 'text-ink-secondary';

const DIRECTION_TONE: Readonly<Record<Direction, DirectionTone>> = {
	up: 'text-gain',
	down: 'text-loss',
	flat: 'text-ink-secondary'
};

/** Semantic text colour class for a signed figure, matching its rounded display direction. */
export function directionTone(value: Amount | null, places = 0): DirectionTone {
	return DIRECTION_TONE[direction(value, places)];
}

/** Semantic text colour class for a transaction amount in detail lists: transfers/internals muted,
 * outflows neutral ink, inflows gain. */
export function amountTone(
	row: Pick<Transaction, 'kind' | 'amount'>
): 'text-ink-secondary' | 'text-ink' | 'text-gain' {
	if (row.kind === 'internal' || row.kind === 'transfer') return 'text-ink-secondary';
	return row.amount.startsWith('-') ? 'text-ink' : 'text-gain';
}
