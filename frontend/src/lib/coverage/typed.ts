// Pure state resolution for TypedFigure account and currency controls.

/** Sentinel `<select>` option value that reveals a text input for a brand-new account name. */
export const NEW_ACCOUNT_OPTION = '\0new-account';

/** Sentinel `<select>` option value that reveals a 3-letter ISO code input for an unlisted currency. */
export const OTHER_CURRENCY_OPTION = '\0other-currency';

export interface AccountResolutionInput {
	accounts: readonly string[];
	fixedAccounts?: readonly string[];
	selectedAccount: string;
	newAccount: string;
}

export interface CurrencyResolutionInput {
	currencies: readonly string[];
	selectedChoice: string | null;
	customCurrency: string | null;
	defaultCurrency?: string;
}

/** Deduplicate non-empty strings while preserving order. */
export function uniqueValues(values: readonly string[]): string[] {
	const seen = new Set<string>();
	const result: string[] = [];
	for (const value of values) {
		if (!value || seen.has(value)) continue;
		seen.add(value);
		result.push(value);
	}
	return result;
}

/** Normalize a currency input to trimmed uppercase ISO form. */
export function normalizeCurrency(value: string): string {
	return value.trim().toUpperCase();
}

/** Deduplicate and normalize non-empty ISO currency codes while preserving order. */
export function uniqueCurrencies(currencies: readonly string[]): string[] {
	const seen = new Set<string>();
	const result: string[] = [];
	for (const raw of currencies) {
		const code = normalizeCurrency(raw);
		if (!code || seen.has(code)) continue;
		seen.add(code);
		result.push(code);
	}
	return result;
}

/** Resolve the active Account `<select>` value against the current typable `accounts` list. */
export function resolveAccountSelection(
	accounts: readonly string[],
	selectedChoice: string
): string {
	if (selectedChoice === NEW_ACCOUNT_OPTION) return NEW_ACCOUNT_OPTION;
	if (selectedChoice && accounts.includes(selectedChoice)) return selectedChoice;
	return '';
}

/** Resolve the effective account name to submit (trimmed when newly typed, empty when incomplete). */
export function resolveAccountValue({
	accounts,
	fixedAccounts,
	selectedAccount,
	newAccount
}: AccountResolutionInput): string {
	if (fixedAccounts?.length) {
		return fixedAccounts.includes(selectedAccount) ? selectedAccount : fixedAccounts[0];
	}
	if (accounts.length === 0) {
		return newAccount.trim();
	}
	const selection = resolveAccountSelection(accounts, selectedAccount);
	if (selection === NEW_ACCOUNT_OPTION) {
		return newAccount.trim();
	}
	return selection;
}

/** Resolve the active Currency `<select>` value (or `OTHER_CURRENCY_OPTION` for unlisted/custom). */
export function resolveCurrencySelection(
	currencies: readonly string[],
	selectedChoice: string | null,
	defaultCurrency = ''
): string {
	const list = uniqueCurrencies(currencies);
	if (list.length === 0) return OTHER_CURRENCY_OPTION;
	if (selectedChoice === OTHER_CURRENCY_OPTION) return OTHER_CURRENCY_OPTION;
	if (selectedChoice !== null) {
		if (selectedChoice === '') return '';
		const normalizedChoice = normalizeCurrency(selectedChoice);
		if (list.includes(normalizedChoice)) return normalizedChoice;
	}
	const normalizedDefault = normalizeCurrency(defaultCurrency);
	if (!normalizedDefault) return '';
	return list.includes(normalizedDefault) ? normalizedDefault : OTHER_CURRENCY_OPTION;
}

/** Resolve the raw text displayed in the custom currency `<input>` when in custom/fallback mode. */
export function resolveCustomCurrencyValue({
	currencies,
	selectedChoice,
	customCurrency,
	defaultCurrency = ''
}: CurrencyResolutionInput): string {
	if (customCurrency !== null) return customCurrency;
	const list = uniqueCurrencies(currencies);
	const normalizedDefault = normalizeCurrency(defaultCurrency);
	if (list.length === 0) return normalizedDefault;
	if (selectedChoice === OTHER_CURRENCY_OPTION) return '';
	return normalizedDefault && !list.includes(normalizedDefault) ? normalizedDefault : '';
}

/** Resolve the effective trimmed uppercase ISO currency code to submit. */
export function resolveCurrencyValue(input: CurrencyResolutionInput): string {
	const selection = resolveCurrencySelection(
		input.currencies,
		input.selectedChoice,
		input.defaultCurrency
	);
	if (selection === OTHER_CURRENCY_OPTION) {
		return normalizeCurrency(resolveCustomCurrencyValue(input));
	}
	return selection;
}
