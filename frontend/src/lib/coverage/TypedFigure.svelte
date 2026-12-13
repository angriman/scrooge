<!--
@component
What an account held at the end of a day where no statement says it, typed by hand as
`scrooge balance` and `scrooge position` take it: its balance, or how many of one instrument
it held. Used both scoped to one account inside the side panel and unscoped in a dialog for
brand-new or unlisted accounts.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import { tick } from 'svelte';
	import { errorMessage, send } from '#lib/api.js';
	import {
		canUsePerShare,
		impliedCostPreview,
		type CostBasisMode
	} from '#lib/holdings/costBasis.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import Button from '#lib/ui/Button.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import {
		NEW_ACCOUNT_OPTION,
		OTHER_CURRENCY_OPTION,
		normalizeCurrency,
		resolveAccountSelection,
		resolveAccountValue,
		resolveCurrencySelection,
		resolveCurrencyValue,
		resolveCustomCurrencyValue,
		resolveInlineCostPayload,
		uniqueCurrencies,
		uniqueValues
	} from './typed.js';

	interface Props {
		/** Whose accounts figures can be typed for. */
		owners: string[];
		/** The person shown, when one is. */
		owner: string | null;
		/** The accounts there are, to choose from or type a new one. */
		accounts: string[];
		currencies: string[];
		today: string;
		token: string;
		/** Called once a figure is typed or removed. */
		ondone: () => void | Promise<void>;
		/** Lock to one owner (hides the person selector). */
		fixedOwner?: string;
		/** Lock to one account or a broker's parts (hides the input when 1; select when > 1). */
		fixedAccounts?: string[];
		/** Whether positions may be typed (false for pension certificates). */
		allowPosition?: boolean;
		/** Initial entry type when `allowPosition` is true (defaults to `'balance'`). */
		initialWhat?: 'balance' | 'position';
		/** Currency code pre-filled before the user edits it. */
		defaultCurrency?: string;
		/** Whether to offer the Remove typed button (false when a list already has remove buttons). */
		showRemove?: boolean;
		/** Defer post-save background price and logo fetches (used in `/welcome` Step 2). */
		deferBackground?: boolean;
		/** Notifies parent while a request is in flight (e.g. Dialog dismissible state). */
		onbusy?: (busy: boolean) => void;
	}

	let {
		owners,
		owner,
		accounts,
		currencies,
		today,
		token,
		ondone,
		fixedOwner,
		fixedAccounts,
		allowPosition = true,
		initialWhat = 'balance',
		defaultCurrency = '',
		showRemove = true,
		deferBackground = false,
		onbusy
	}: Props = $props();

	const uid = $props.id();

	let chosenWhat = $state<'balance' | 'position' | null>(null);
	let whose = $state('');
	let chosenAccount = $state('');
	let newAccount = $state('');
	let day = $state('');
	let figure = $state('');
	let chosenCurrency = $state<string | null>(null);
	let customCurrency = $state<string | null>(null);
	let symbol = $state('');
	let tab = $state('');
	let costOpen = $state(false);
	let costMode = $state<CostBasisMode>('total');
	let costAmount = $state('');
	let costDate = $state('');
	let costNote = $state('');
	let busy = $state(false);
	let problem = $state<string | null>(null);
	let done = $state<string | null>(null);

	let newAccountInput = $state<HTMLInputElement | null>(null);
	let customCurrencyInput = $state<HTMLInputElement | null>(null);

	const accountChoices = $derived(uniqueValues(accounts));
	const fixedAccountChoices = $derived(fixedAccounts ? uniqueValues(fixedAccounts) : []);
	const currencyChoices = $derived(uniqueCurrencies(currencies));

	const what = $derived(allowPosition ? (chosenWhat ?? initialWhat) : 'balance');
	const person = $derived(
		fixedOwner || whose || (owner && owners.includes(owner) ? owner : owners[0]) || ''
	);
	const accountSelection = $derived(resolveAccountSelection(accountChoices, chosenAccount));
	const account = $derived(
		resolveAccountValue({
			accounts: accountChoices,
			fixedAccounts: fixedAccountChoices,
			selectedAccount: chosenAccount,
			newAccount
		})
	);
	const currencySelection = $derived(
		resolveCurrencySelection(currencyChoices, chosenCurrency, defaultCurrency)
	);
	const customCurrencyValue = $derived(
		resolveCustomCurrencyValue({
			currencies: currencyChoices,
			selectedChoice: chosenCurrency,
			customCurrency,
			defaultCurrency
		})
	);
	const currency = $derived(
		resolveCurrencyValue({
			currencies: currencyChoices,
			selectedChoice: chosenCurrency,
			customCurrency,
			defaultCurrency
		})
	);
	const showCurrencyPlaceholder = $derived(
		!normalizeCurrency(defaultCurrency) || currencySelection === ''
	);

	const positionHolding = $derived({ type: tab === 'ETFs' ? 'etf' : 'stock' });
	const positionLike = $derived({ quantity: figure.trim() || '0' });
	const allowPerShare = $derived(canUsePerShare(positionHolding, positionLike));
	const hasNonPositiveQuantity = $derived.by(() => {
		const trimmed = figure.trim();
		if (!trimmed) return false;
		const parsed = Number(trimmed);
		return Number.isFinite(parsed) && parsed <= 0;
	});
	const showPerShareToggle = $derived(!hasNonPositiveQuantity);
	const effectiveCostMode = $derived<CostBasisMode>(allowPerShare ? costMode : 'total');
	const costPreview = $derived(
		currency
			? impliedCostPreview(costAmount, effectiveCostMode, positionHolding, positionLike)
			: null
	);
	const costModeOptions = $derived([
		{ value: 'total' as const, label: t('holdings.costBasisModeTotal') },
		{ value: 'per_share' as const, label: t('holdings.costBasisModePerShare') }
	]);
	const costAmountLabel = $derived.by(() => {
		const perShare = showPerShareToggle && costMode === 'per_share';
		if (currency) {
			return t(perShare ? 'holdings.costBasisPerShareLabel' : 'holdings.costBasisAmountLabel', {
				currency
			});
		}
		return t(perShare ? 'typed.costBasisPerShareLabel' : 'typed.costBasisTotalLabel');
	});

	function resetCostFields() {
		costOpen = false;
		costMode = 'total';
		costAmount = '';
		costDate = '';
		costNote = '';
	}

	function handleWhatChange(event: Event) {
		const value = (event.currentTarget as HTMLSelectElement).value;
		chosenWhat = value === 'position' ? 'position' : 'balance';
		problem = null;
		if (chosenWhat === 'balance') {
			resetCostFields();
		}
	}

	function handleAccountChange(event: Event) {
		const value = (event.currentTarget as HTMLSelectElement).value;
		chosenAccount = value;
		if (value === NEW_ACCOUNT_OPTION) {
			void tick().then(() => newAccountInput?.focus());
		}
	}

	function handleCurrencyChange(event: Event) {
		const value = (event.currentTarget as HTMLSelectElement).value;
		chosenCurrency = value;
		if (value === OTHER_CURRENCY_OPTION) {
			customCurrency = '';
			void tick().then(() => customCurrencyInput?.focus());
		} else {
			customCurrency = null;
		}
	}

	async function submit(remove: boolean) {
		const submittedAccount = account;
		const submittedDay = day;
		const submittedCurrency = currency;
		if (busy || !submittedAccount) return;
		if (!remove && (!figure.trim() || !submittedCurrency)) return;
		if (remove && (!submittedDay || (what === 'position' && !symbol.trim()))) return;

		const { payload: costPayload, errorKey: costError } = resolveInlineCostPayload(
			what,
			remove,
			{ amount: costAmount, mode: costMode, date: costDate, note: costNote },
			{ quantity: figure, currency: submittedCurrency, tab }
		);
		if (costError) {
			problem = t(costError);
			return;
		}

		busy = true;
		onbusy?.(true);
		problem = null;
		done = null;
		const body = {
			owner: person,
			account: submittedAccount,
			day: submittedDay,
			what,
			remove,
			symbol,
			currency: submittedCurrency,
			...(what === 'balance' ? { amount: figure } : { quantity: figure }),
			...(tab ? { tab } : {}),
			...(deferBackground ? { defer_background: true } : {}),
			...(costPayload ?? {})
		};
		const answer = await send<{ symbol: string | null }>('/api/accounts/typed', body, token);
		busy = false;
		onbusy?.(false);
		if (!answer.ok) {
			problem = errorMessage(answer);
			return;
		}
		done = remove
			? t('typed.removed', { account: submittedAccount, day: submittedDay })
			: t('typed.kept', { account: submittedAccount, day: submittedDay });
		figure = '';
		resetCostFields();
		await ondone();
		await tick();
		if (!fixedAccountChoices.length) {
			if (!remove && accountChoices.includes(submittedAccount)) {
				chosenAccount = submittedAccount;
				newAccount = '';
			} else if (
				remove &&
				chosenAccount !== NEW_ACCOUNT_OPTION &&
				!accountChoices.includes(chosenAccount)
			) {
				chosenAccount = '';
			}
		}
	}

	function typeIt(event: SubmitEvent) {
		event.preventDefault();
		void submit(false);
	}

	const field = controlClass({
		className: 'w-full border-line-strong/50 bg-panel motion-reduce:transition-none'
	});
	const monoField = controlClass({
		mono: true,
		className: 'w-full border-line-strong/50 bg-panel uppercase motion-reduce:transition-none'
	});
	const numericField = controlClass({
		className: 'w-full border-line-strong/50 bg-panel tabular-nums motion-reduce:transition-none'
	});
	const costAmountField = controlClass({
		className:
			'w-full border-line-strong/50 bg-panel pr-14 tabular-nums motion-reduce:transition-none'
	});
	const uppercaseField = controlClass({
		className: 'w-full border-line-strong/50 bg-panel uppercase motion-reduce:transition-none'
	});
	const label = 'flex flex-col gap-1 text-caption text-ink-secondary';
</script>

<form onsubmit={typeIt} class="grid grid-cols-1 gap-3 sm:grid-cols-2">
	{#if allowPosition}
		<label class={label}>
			{t('typed.whatLabel')}
			<select value={what} onchange={handleWhatChange} class={field}>
				<option value="balance">{t('typed.balance')}</option>
				<option value="position">{t('typed.position')}</option>
			</select>
		</label>
	{/if}
	{#if !fixedOwner && owners.length > 1}
		<label class={label}>
			{t('typed.ownerLabel')}
			<select
				value={person}
				onchange={(event) => (whose = event.currentTarget.value)}
				class={field}
			>
				{#each owners as name (name)}<option value={name}>{name}</option>{/each}
			</select>
		</label>
	{/if}
	{#if fixedAccountChoices.length > 1}
		<label class={label}>
			{t('accounts.partLabel')}
			<select
				value={account}
				onchange={(event) => (chosenAccount = event.currentTarget.value)}
				class={field}
			>
				{#each fixedAccountChoices as name (name)}<option value={name}>{name}</option>{/each}
			</select>
		</label>
	{:else if fixedAccountChoices.length === 0}
		{#if accountChoices.length > 0}
			<label class="{label} col-span-full">
				{t('investments.colAccount')}
				<select value={accountSelection} onchange={handleAccountChange} required class={field}>
					<option value="">{t('typed.accountChoosePlaceholder')}</option>
					{#each accountChoices as name (name)}<option value={name}>{name}</option>{/each}
					<option value={NEW_ACCOUNT_OPTION}>{t('typed.newAccountOption')}</option>
				</select>
			</label>
			{#if accountSelection === NEW_ACCOUNT_OPTION}
				<label class="{label} col-span-full">
					{t('typed.newAccountLabel')}
					<input
						bind:this={newAccountInput}
						bind:value={newAccount}
						required
						maxlength="80"
						placeholder={t('typed.newAccountPlaceholder')}
						class={field}
					/>
				</label>
			{/if}
		{:else}
			<label class="{label} col-span-full">
				{t('investments.colAccount')}
				<input
					bind:value={newAccount}
					required
					maxlength="80"
					placeholder={t('typed.newAccountPlaceholder')}
					class={field}
				/>
			</label>
		{/if}
	{/if}
	<label class={label}>
		{t('typed.dayLabel')}
		<input bind:value={day} required type="date" max={today} class={field} />
	</label>
	{#if what === 'position'}
		<label class={label}>
			{t('typed.symbolLabel')}
			<input
				bind:value={symbol}
				required
				maxlength="20"
				placeholder="NESN.SW"
				spellcheck="false"
				class={monoField}
			/>
		</label>
	{/if}
	<label class={label}>
		{what === 'balance' ? t('typed.amountLabel') : t('holdings.colQuantity')}
		<input
			bind:value={figure}
			inputmode="decimal"
			placeholder={what === 'balance' ? '1250.50' : '10'}
			class={numericField}
		/>
	</label>
	{#if currencyChoices.length > 0}
		<label class={label}>
			{t('typed.currencyLabel')}
			<select value={currencySelection} onchange={handleCurrencyChange} required class={field}>
				{#if showCurrencyPlaceholder}
					<option value="">{t('typed.currencyChoosePlaceholder')}</option>
				{/if}
				{#each currencyChoices as code (code)}<option value={code}>{code}</option>{/each}
				<option value={OTHER_CURRENCY_OPTION}>{t('typed.otherCurrencyOption')}</option>
			</select>
		</label>
		{#if currencySelection === OTHER_CURRENCY_OPTION}
			<label class={label}>
				{t('typed.customCurrencyLabel')}
				<input
					bind:this={customCurrencyInput}
					value={customCurrencyValue}
					oninput={(event) => (customCurrency = event.currentTarget.value)}
					required
					maxlength="3"
					placeholder="CAD"
					spellcheck="false"
					autocomplete="off"
					class={uppercaseField}
				/>
			</label>
		{/if}
	{:else}
		<label class={label}>
			{t('typed.currencyLabel')}
			<input
				value={customCurrencyValue}
				oninput={(event) => (customCurrency = event.currentTarget.value)}
				required
				maxlength="3"
				placeholder="CHF"
				spellcheck="false"
				autocomplete="off"
				class={uppercaseField}
			/>
		</label>
	{/if}
	{#if what === 'position'}
		<label class={label}>
			{t('typed.tabLabel')}
			<select bind:value={tab} class={field}>
				<option value="">{t('typed.tabKnown')}</option>
				<option value="Stocks">{t('asset.Stocks')}</option>
				<option value="ETFs">{t('asset.ETFs')}</option>
			</select>
		</label>
		<div class="col-span-full border-t border-line/70 pt-2">
			<button
				type="button"
				aria-expanded={costOpen}
				aria-controls="typed-cost-{uid}"
				onclick={() => {
					costOpen = !costOpen;
					problem = null;
				}}
				class="inline-flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-1 text-left text-small font-medium text-ink-secondary transition-colors hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:min-h-8"
			>
				<span class="flex items-center gap-1.5">
					<ChevronDown
						class={cn(
							'size-3.5 shrink-0 text-ink-muted transition-transform motion-reduce:transition-none',
							costOpen && 'rotate-180'
						)}
						aria-hidden="true"
					/>
					<span>{t('typed.costBasisToggle')}</span>
				</span>
				<span class="text-caption font-normal text-ink-muted">
					{t(costAmount.trim() ? 'typed.costBasisAdded' : 'typed.optional')}
				</span>
			</button>
			{#if costOpen}
				<div id="typed-cost-{uid}" class="mt-2 flex flex-col gap-2.5">
					{#if showPerShareToggle}
						<div>
							<Segmented
								label={t('holdings.costBasisModeAria')}
								value={costMode}
								options={costModeOptions}
								onchange={(chosen) => {
									costMode = chosen;
									problem = null;
								}}
							/>
						</div>
					{/if}

					<label class={label}>
						<span>{costAmountLabel}</span>
						<div class="relative flex items-center">
							<input
								type="text"
								inputmode="decimal"
								autocomplete="off"
								bind:value={costAmount}
								disabled={busy}
								placeholder="0.00"
								oninput={() => (problem = null)}
								class={currency ? costAmountField : numericField}
							/>
							{#if currency}
								<span
									class="pointer-events-none absolute right-3 text-small text-ink-muted"
									aria-hidden="true"
								>
									{currency}
								</span>
							{/if}
						</div>
						{#if costPreview}
							<p class="text-caption text-ink-muted tabular-nums">
								{t(
									costPreview.kind === 'total'
										? 'holdings.costBasisImpliedTotal'
										: 'holdings.costBasisImpliedPerShare',
									{ amount: costPreview.amount, currency }
								)}
							</p>
						{/if}
					</label>

					<div class="grid grid-cols-1 items-start gap-x-3 gap-y-2 sm:grid-cols-2">
						<label class="{label} order-1">
							<span>{t('holdings.costBasisDateLabel')}</span>
							<input
								type="date"
								bind:value={costDate}
								max={today}
								disabled={busy}
								aria-describedby="typed-cost-date-hint-{uid}"
								oninput={() => (problem = null)}
								class={numericField}
							/>
						</label>

						<p
							id="typed-cost-date-hint-{uid}"
							class="order-2 text-caption text-ink-muted sm:order-3 sm:col-span-2"
						>
							{t('holdings.costBasisDateHint')}
						</p>

						<label class="{label} order-3 sm:order-2">
							<span>{t('holdings.costBasisNoteLabel')}</span>
							<input
								type="text"
								maxlength={500}
								bind:value={costNote}
								disabled={busy}
								placeholder={t('holdings.costBasisNotePlaceholder')}
								oninput={() => (problem = null)}
								class={field}
							/>
						</label>
					</div>
				</div>
			{/if}
		</div>
	{/if}
	<div class="col-span-full flex flex-wrap gap-2 pt-0.5">
		<Button
			type="submit"
			variant="primary"
			disabled={busy || !account || !figure.trim() || !currency}
		>
			{busy ? t('settings.saving') : t('typed.keep')}
		</Button>
		{#if showRemove}
			<Button
				variant="secondary"
				disabled={busy || !account || !day || (what === 'position' && !symbol.trim())}
				onclick={() => submit(true)}
			>
				{t('typed.remove')}
			</Button>
		{/if}
	</div>
</form>
{#if problem}<p class="mt-2 text-small text-loss" role="alert">{problem}</p>{/if}
{#if done}<p class="mt-2 text-small text-gain" role="status">{done}</p>{/if}
