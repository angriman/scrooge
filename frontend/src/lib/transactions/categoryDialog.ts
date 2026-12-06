import type {
	CategoryChangeRequest,
	CategoryPreview,
	DirectionCounts,
	RuleAction,
	RuleDirection
} from '#lib/types.js';

const ZERO_COUNTS: DirectionCounts = { out: 0, in: 0, both: 0 };

/** Infer inflow/outflow direction from a signed decimal amount string while preview loads. */
export function amountDirection(amount: string): 'in' | 'out' {
	const trimmed = amount.trim();
	if (!trimmed || trimmed.startsWith('-')) return 'out';
	return Number(trimmed) > 0 ? 'in' : 'out';
}

/** Matching counts of OTHER transactions for the currently selected rule action. */
export function countsForAction(
	preview: CategoryPreview | null,
	action: RuleAction
): DirectionCounts {
	if (!preview) return ZERO_COUNTS;
	if (action === 'update' && preview.matched_rule) return preview.matched_rule.other_matches;
	if (action === 'add') return preview.rule_matches;
	return preview.manual_matches;
}

/** Pick the count corresponding to a direction choice (`'out'`, `'in'`, or `''` for both). */
export function countForDirection(counts: DirectionCounts, direction: RuleDirection): number {
	if (direction === 'out') return counts.out;
	if (direction === 'in') return counts.in;
	return counts.both;
}

/** Default direction and `applyMatching` toggle when the user switches rule action. */
export function defaultsForAction(
	preview: CategoryPreview,
	action: RuleAction
): { direction: RuleDirection; applyMatching: boolean } {
	if (action === 'update' && preview.matched_rule) {
		return {
			direction: preview.matched_rule.direction,
			applyMatching: preview.matched_rule.other_matches.both > 0
		};
	}
	if (action === 'add') {
		return {
			direction: preview.direction,
			applyMatching: preview.rule_matches.both > 0
		};
	}
	return {
		direction: preview.direction,
		applyMatching: false
	};
}

/** Whether submitting would be a true no-op (same category, no rule change, no matching rows). */
export function isNoopCategoryChange(
	rowCategory: string | null,
	category: string,
	action: RuleAction,
	applyMatching: boolean
): boolean {
	return category === rowCategory && action === 'none' && !applyMatching;
}

/** Build the request payload sent to `POST /api/transactions/category`. */
export function buildCategoryChangeRequest(params: {
	category: string;
	action: RuleAction;
	applyMatching: boolean;
	direction: RuleDirection;
	preview: CategoryPreview | null;
}): CategoryChangeRequest {
	const { category, action, applyMatching, direction, preview } = params;
	const needsDirection = action !== 'none' || applyMatching;
	const request: CategoryChangeRequest = {
		category,
		rule_action: action,
		apply_matching: applyMatching
	};
	if (needsDirection) {
		request.direction = direction;
	}
	if (action === 'update' && preview?.matched_rule) {
		request.rule = {
			file: preview.matched_rule.file,
			position: preview.matched_rule.position,
			version: preview.matched_rule.version
		};
	}
	return request;
}
