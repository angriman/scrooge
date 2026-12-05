// Shared input/select/textarea styling using semantic design-system tokens.

import { cn } from './cn.js';

export interface ControlStyleOptions {
	mono?: boolean;
	invalid?: boolean;
	className?: string;
}

/** Canonical control classes: 44px touch target on mobile, 32px compact height on desktop. */
export function controlClass(options: ControlStyleOptions = {}): string {
	const { mono = false, invalid = false, className } = options;
	return cn(
		'h-11 rounded-control border bg-raised px-2.5 text-small text-ink transition-colors placeholder:text-ink-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-1 focus-visible:ring-offset-page disabled:opacity-60 sm:h-8',
		invalid ? 'border-loss focus:border-loss' : 'border-line focus:border-brand',
		mono && 'font-mono',
		className
	);
}
