<script lang="ts">
	import { invalidate } from '$app/navigation';
	import { clearGetCache, errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import SystemSettings from '#lib/settings/SystemSettings.svelte';
	import { backupSuccessSummary, type SystemFeedback } from '#lib/settings/system.js';
	import type { SystemBackupResult } from '#lib/types.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let rechecking = $state(false);
	let backingUp = $state(false);
	let recheckError = $state<string | null>(null);
	let backupFeedback = $state<SystemFeedback | null>(null);

	async function handleRecheck() {
		if (rechecking) return;
		rechecking = true;
		recheckError = null;
		try {
			clearGetCache();
			await invalidate('api:settings:system');
		} catch {
			recheckError = t('settings.systemRecheckError');
		} finally {
			rechecking = false;
		}
	}

	async function handleBackup() {
		if (backingUp || !data.system.can_backup) return;
		backingUp = true;
		backupFeedback = null;
		try {
			const done = await send<SystemBackupResult>(
				'/api/settings/system/backup',
				{},
				data.session.token
			);
			const problem = errorMessage(done);
			if (problem !== null) {
				backupFeedback = { tone: 'loss', message: problem };
				return;
			}
			backupFeedback = backupSuccessSummary(done.sent);
			await invalidate('api:settings:system');
		} finally {
			backingUp = false;
		}
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionSystem') })}</title>
</svelte:head>

<SystemSettings
	system={data.system}
	{rechecking}
	{backingUp}
	{recheckError}
	{backupFeedback}
	onrecheck={handleRecheck}
	onbackup={handleBackup}
/>
