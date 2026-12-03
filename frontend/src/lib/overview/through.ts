// Which statement-coverage day the net-worth hero shows alongside its valuation date, if any.
// Always uses the same monthly-statement floor (`covered`) as the navbar when present, falling
// back to `through` only when there are no open monthly accounts.

import type { Day } from '#lib/types.js';

/** The statement floor shown after "· statements up to": uses `covered` (the header's monthly
 * statement floor) when present, otherwise `through`, and returns it whenever the latest
 * valuation `day` extends past that floor. */
export function statementsUpTo(through: Day | null, day: Day, covered: Day | null): Day | null {
	const floor = covered ?? through;
	// ISO days sort as text.
	return floor !== null && floor < day ? floor : null;
}
