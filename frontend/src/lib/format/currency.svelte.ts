export type CurrencyDisplay = 'symbol' | 'code';

let current = $state<CurrencyDisplay>('symbol');

export function getCurrencyDisplay(): CurrencyDisplay {
	return current;
}

export function setCurrencyDisplay(display: CurrencyDisplay): void {
	current = display;
}
