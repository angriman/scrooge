<script lang="ts">
	import { resolve } from '$app/paths';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import PenLine from '@lucide/svelte/icons/pen-line';
	import { goto, invalidateAll } from '$app/navigation';
	import { page } from '$app/state';
	import { errorMessage, send } from '#lib/api.js';
	import AccountDetails from '#lib/coverage/AccountDetails.svelte';
	import {
		accountKey,
		accountParam,
		allClosedSummary,
		closeAccount,
		earliestSpanDay,
		findAccount,
		type CloseResult
	} from '#lib/coverage/accounts.js';
	import Checks from '#lib/coverage/Checks.svelte';
	import Coverage from '#lib/coverage/Coverage.svelte';
	import { heldTogether } from '#lib/coverage/held.js';
	import TypedFigure from '#lib/coverage/TypedFigure.svelte';
	import { day, todayIso } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { sourceLabel } from '#lib/i18n/sources.js';
	import Notices from '#lib/overview/Notices.svelte';
	import { parseRange, resolveRange, standardRangeOptions, type Range } from '#lib/period.js';
	import type { StatementsAccount } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import SidePanel from '#lib/ui/SidePanel.svelte';
	import { detailOf, here, setDetail } from '#lib/view.js';
	import type { PageProps } from './$types';

	type Statement = StatementsAccount['statements'][number];

	let { data }: PageProps = $props();

	const listed = $derived(data.listed);
	const owner = $derived(page.url.searchParams.get('owner'));
	const importHref = $derived(
		owner ? `${resolve('/import')}?owner=${encodeURIComponent(owner)}` : undefined
	);
	const single = $derived(data.session.people.length < 2);
	const people = $derived(!single && !owner);
	const today = todayIso();
	const canTypeAny = $derived(!data.session.read_only && data.session.typing.length > 0);

	// A closed account keeps its history but is listed apart, and is never behind.
	const opened = $derived(listed.accounts.filter((account) => !account.closed));
	const closed = $derived(listed.accounts.filter((account) => account.closed));
	const staged = $derived(opened.filter((account) => account.staged).length);
	const earliest = $derived(earliestSpanDay(listed.accounts));
	const availableRanges = $derived(standardRangeOptions(earliest, today));
	const askedRange = $derived(parseRange(here().searchParams.get('range'), '1y'));
	const range = $derived<Range>(resolveRange(askedRange, availableRanges, '1y', earliest, today));

	const accountQuery = $derived(detailOf(here(), 'account'));
	const chosenAccount = $derived(findAccount(listed.accounts, accountQuery));
	const chosenKey = $derived(chosenAccount ? accountKey(chosenAccount) : null);

	// Remember the last shown account so focus returns to its row on close and its body stays
	// populated during the closing animation.
	let lastKey = $state<string | null>(null);
	let displayedAccount = $state<StatementsAccount | null>(null);
	$effect(() => {
		if (chosenAccount && chosenKey) {
			lastKey = chosenKey;
			displayedAccount = chosenAccount;
		}
	});
	const panelAccount = $derived(chosenAccount ?? displayedAccount);

	const rowButtons = new Map<string, HTMLButtonElement>();
	function registerRow(key: string, el: HTMLButtonElement | null) {
		if (el) rowButtons.set(key, el);
		else rowButtons.delete(key);
	}

	function chooseAccount(account: StatementsAccount) {
		const key = accountKey(account);
		void setDetail('account', chosenKey === key ? null : accountParam(account, listed.accounts));
	}

	function closePanel() {
		void setDetail('account', null);
	}

	function returnAccountFocus(): HTMLElement | null {
		return lastKey ? (rowButtons.get(lastKey) ?? null) : null;
	}

	let typingOpen = $state(false);
	let typingBusy = $state(false);
	let typeButtonRef = $state<HTMLButtonElement | null>(null);
	let pendingStatement = $state<Statement | null>(null);
	let removeReturnFocus = $state<HTMLElement | null>(null);
	let statementBusy = $state(false);
	let statementError = $state<string | null>(null);

	// Taking a statement back stages it again; either way it then waits on the import page.
	function requestRemove(
		statement: Statement,
		trigger?: HTMLElement | null
	): Promise<string | null> {
		removeReturnFocus =
			trigger ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
		statementError = null;
		pendingStatement = statement;
		return Promise.resolve(null);
	}

	async function confirmRemoveStatement() {
		const statement = pendingStatement;
		if (!statement || statementBusy) return;
		statementBusy = true;
		statementError = null;
		try {
			const action = statement.committed ? 'uncommit' : 'discard';
			const done = await send<{ owner: string }>(
				`/api/statements/${statement.id}/${action}`,
				{},
				data.session.token
			);
			if (!done.ok) {
				statementError = errorMessage(done);
				return;
			}
			pendingStatement = null;
			await goto(`${resolve('/import')}?owner=${encodeURIComponent(done.sent.owner)}`);
		} finally {
			statementBusy = false;
		}
	}

	const pendingStatementMessage = $derived.by(() => {
		if (!pendingStatement) return '';
		return pendingStatement.committed
			? t('accounts.confirmUncommit', { filename: pendingStatement.filename })
			: t(
					pendingStatement.transactions === 1
						? 'accounts.confirmDiscardOne'
						: 'accounts.confirmDiscardMany',
					{ filename: pendingStatement.filename, count: pendingStatement.transactions }
				);
	});
	// A broker's currencies are closed and opened together: the API takes the name listed here.
	async function change(account: StatementsAccount, action: string, extra: object) {
		const done = await send(
			`/api/accounts/${action}`,
			{ owner: account.owner, account: account.account, ...extra },
			data.session.token
		);
		if (!done.ok) return errorMessage(done);
		await invalidateAll();
		return null;
	}
	async function close(
		account: StatementsAccount,
		when: string,
		allowDust = false
	): Promise<CloseResult> {
		const result = await closeAccount(account, when, data.session.token, allowDust);
		if (result.status === 'closed') {
			await invalidateAll();
		}
		return result;
	}
	const reopen = (account: StatementsAccount) => change(account, 'reopen', {});
	const quiet = (account: StatementsAccount, on: boolean) =>
		change(account, 'quiet', { quiet: on });

	async function afterTyped() {
		await invalidateAll();
		const activeParam = detailOf(here(), 'account');
		if (activeParam && !findAccount(listed.accounts, activeParam)) {
			await setDetail('account', null);
		}
	}

	const behind = $derived(opened.filter((account) => account.behind).length);
	const closedSummary = $derived(allClosedSummary(opened.length, closed.length));
	const held = $derived(heldTogether(listed.accounts, listed.total));
	const title = $derived(
		single
			? t('accounts.title')
			: owner
				? t('accounts.ownerTitle', { owner })
				: t('accounts.householdTitle')
	);
	const typableAccountNames = $derived([
		...new Set(
			listed.accounts
				.filter((account) => account.typable !== 'none')
				.flatMap((account) => account.parts)
		)
	]);
</script>

<svelte:head>
	<title>{t('accounts.pageTitle')}</title>
</svelte:head>

<h1 class="sr-only">{t('accounts.title')}</h1>

<Notices
	attention={data.attention}
	onePerson={single || owner !== null}
	readOnly={data.session.read_only}
/>

{#each listed.errors as error (error)}
	<Notice tone="caution" icon={CircleAlert} role="status" class="mb-4">{error}</Notice>
{/each}

{#snippet manualBalanceButton()}
	<Button
		bind:ref={typeButtonRef}
		variant="secondary"
		onclick={() => (typingOpen = true)}
		title={t('typed.note')}
	>
		<PenLine class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
		<span>{t('typed.button')}</span>
	</Button>
{/snippet}

{#if !listed.accounts.length}
	<EmptyState
		level="h2"
		heading={t('overview.emptyHeading')}
		body={t('accounts.emptyBody')}
		importCta={!data.session.read_only}
		{importHref}
	/>
	{#if canTypeAny}
		<div class="mt-4 flex flex-col items-center gap-2">
			{@render manualBalanceButton()}
			<p class="text-center text-caption text-ink-muted">{t('typed.note')}</p>
		</div>
	{/if}
{:else}
	<!-- The lead: what the accounts hold now, then up to when every statement of them is in. -->
	<section class="rounded-lead border border-line bg-panel px-5 py-5" aria-labelledby="accounts">
		<div class="flex flex-wrap items-start justify-between gap-3">
			<div class="min-w-0">
				<h2 id="accounts" class="text-small text-ink-secondary">{title}</h2>
				<p class="mt-1 text-figure font-medium tracking-tight text-ink sm:text-hero">
					{#if held.total !== null}
						<Amount value={held.total} currency={listed.currency} />
					{:else}
						<span class="text-figure text-ink-secondary">{t('accounts.noBalance')}</span>
					{/if}
				</p>
			</div>
			{#if canTypeAny}
				{@render manualBalanceButton()}
			{/if}
		</div>
		<p class="mt-1 text-small text-ink-muted">
			{#if closedSummary}
				{closedSummary}
			{:else}
				{opened.length === 1
					? t('accounts.countOne')
					: t('accounts.countMany', { count: opened.length })}, {#if listed.covered}{t(
						'accounts.allInUpTo',
						{ date: day(listed.covered) }
					)}{:else}{t('accounts.nothingCommitted')}{/if}{#if behind},
					<span class="text-caution">{t('accounts.behindCount', { count: behind })}</span
					>{/if}{#if staged},
					<span class="text-brand">{t('accounts.stagedCount', { count: staged })}</span
					>{/if}{#if !behind && !staged}, {t('accounts.noneBehind')}{/if}.
			{/if}
		</p>
		{#if held.total !== null && held.unknown}
			<p class="mt-1 text-small text-ink-muted">
				{held.unknown === 1
					? t('accounts.unknownOne')
					: t('accounts.unknownMany', { count: held.unknown })}
			</p>
		{/if}
	</section>

	{#if opened.length}
		<Coverage
			accounts={opened}
			currency={listed.currency}
			{today}
			{earliest}
			{people}
			selected={chosenKey}
			onchoose={chooseAccount}
			{registerRow}
		/>
	{/if}
	{#if closed.length}
		<Coverage
			accounts={closed}
			currency={listed.currency}
			{today}
			{earliest}
			{people}
			selected={chosenKey}
			onchoose={chooseAccount}
			{registerRow}
			title={closed.length === 1
				? t('accounts.closedOne')
				: t('accounts.closedMany', { count: closed.length })}
		/>
	{/if}

	<SidePanel
		open={Boolean(chosenAccount)}
		title={panelAccount ? panelAccount.account : ''}
		subject={chosenKey}
		onclose={closePanel}
		returnFocus={returnAccountFocus}
	>
		{#snippet meta()}
			{#if panelAccount}
				<span class="flex flex-wrap items-center gap-1.5">
					{#if people}
						<span class="text-ink-secondary">{panelAccount.owner}</span>
						<span aria-hidden="true">·</span>
					{/if}
					<span
						>{sourceLabel(panelAccount.source, panelAccount.label) || t('accounts.typedOnly')}</span
					>
					{#if panelAccount.closed}
						<span aria-hidden="true">·</span>
						<span>{t('accounts.closedOnMeta', { date: day(panelAccount.closed) })}</span>
					{/if}
				</span>
			{/if}
		{/snippet}
		{#if panelAccount}
			{#key accountKey(panelAccount)}
				<AccountDetails
					account={panelAccount}
					currency={listed.currency}
					{today}
					balanceRange={range}
					currencies={data.session.currencies}
					token={data.session.read_only ? null : data.session.token}
					canType={!data.session.read_only && data.session.typing.includes(panelAccount.owner)}
					onremove={data.session.read_only ? undefined : requestRemove}
					onclose={data.session.read_only
						? undefined
						: (when, allowDust) => close(panelAccount, when, allowDust)}
					onreopen={data.session.read_only ? undefined : () => reopen(panelAccount)}
					onquiet={data.session.read_only ? undefined : (on) => quiet(panelAccount, on)}
					ontyped={afterTyped}
				/>
			{/key}
		{/if}
	</SidePanel>

	{#if listed.checks.length}
		<div class="mt-6">
			<Checks
				checks={listed.checks}
				open={page.url.hash === '#checks'}
				single={single || owner !== null}
			/>
		</div>
	{/if}
{/if}

{#if canTypeAny}
	<Dialog
		bind:open={typingOpen}
		title={t('typed.title')}
		description={t('typed.note')}
		dismissible={!typingBusy}
		returnFocus={() => typeButtonRef}
	>
		<TypedFigure
			owners={data.session.typing}
			{owner}
			accounts={typableAccountNames}
			currencies={data.session.currencies}
			{today}
			token={data.session.token}
			ondone={afterTyped}
			onbusy={(state) => (typingBusy = state)}
		/>
	</Dialog>
{/if}

<ConfirmDialog
	open={pendingStatement !== null}
	title={pendingStatement?.committed ? t('accounts.takeBack') : t('accounts.remove')}
	message={pendingStatementMessage}
	confirmLabel={pendingStatement?.committed ? t('accounts.takeBack') : t('accounts.remove')}
	busy={statementBusy}
	error={statementError}
	returnFocus={() => removeReturnFocus}
	onconfirm={confirmRemoveStatement}
	oncancel={() => {
		pendingStatement = null;
		statementError = null;
	}}
/>
