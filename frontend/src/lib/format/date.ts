// Days as the app writes them. The API sends a day as ISO text (`2026-09-30`); it is read
// here as the day it names, never as an instant, so no time zone moves it.

import { getLanguage, type Language } from '#lib/i18n/index.svelte.js';

const MONTHS: Record<Language, readonly string[]> = {
	en: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
	it: ['Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu', 'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic']
};
const MONTH_NAMES: Record<Language, readonly string[]> = {
	en: [
		'January',
		'February',
		'March',
		'April',
		'May',
		'June',
		'July',
		'August',
		'September',
		'October',
		'November',
		'December'
	],
	it: [
		'Gennaio',
		'Febbraio',
		'Marzo',
		'Aprile',
		'Maggio',
		'Giugno',
		'Luglio',
		'Agosto',
		'Settembre',
		'Ottobre',
		'Novembre',
		'Dicembre'
	]
};
const WEEKDAYS: Record<Language, readonly string[]> = {
	en: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
	it: ['Dom', 'Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab']
};
const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

function parts(text: string): [year: number, month: number, day: number] {
	const found = ISO_DAY.exec(text);
	if (!found) {
		throw new RangeError(`Not a day: ${JSON.stringify(text)}`);
	}
	return [Number(found[1]), Number(found[2]), Number(found[3])];
}

/** `30 Sep 2026`. */
export function day(text: string, language: Language = getLanguage()): string {
	const [year, month, date] = parts(text);
	return `${date} ${MONTHS[language][month - 1]} ${year}`;
}

/** `30 Sep`, for a day whose year goes without saying. */
export function dayOfYear(text: string, language: Language = getLanguage()): string {
	const [, month, date] = parts(text);
	return `${date} ${MONTHS[language][month - 1]}`;
}

/** `Tue 16 Sep`, and its year when it is not `thisYear`: a day in a list of days. */
export function weekday(
	text: string,
	thisYear: number,
	language: Language = getLanguage()
): string {
	const [year, month, date] = parts(text);
	const name = WEEKDAYS[language][new Date(Date.UTC(year, month - 1, date)).getUTCDay()];
	return `${name} ${date} ${MONTHS[language][month - 1]}${year === thisYear ? '' : ` ${year}`}`;
}

/** `Sep 2026`. */
export function month(text: string, language: Language = getLanguage()): string {
	const [year, month] = parts(text);
	return `${MONTHS[language][month - 1]} ${year}`;
}

/** The midnight that starts the day `text` names, where the reader is: what a chart's time
 * scale places, and ticks on, in local time. */
export function toDate(text: string): Date {
	const [year, month, date] = parts(text);
	return new Date(year, month - 1, date);
}

/** `Sep 2026`, of a local midnight such as a chart's tick. */
export function monthOf(date: Date, language: Language = getLanguage()): string {
	return `${MONTHS[language][date.getMonth()]} ${date.getFullYear()}`;
}

/** `Aug`, `Sep`, and `Jan 2027` on January: a chart's month tick, naming the year once a year. */
export function monthTickOf(date: Date, language: Language = getLanguage()): string {
	return date.getMonth() === 0 ? monthOf(date, language) : MONTHS[language][date.getMonth()];
}

/** `Sep`, of a local midnight such as a timeline tick whose year is shown on January. */
export function shortMonthOf(date: Date, language: Language = getLanguage()): string {
	return MONTHS[language][date.getMonth()];
}

/** `Sep`, of a 1-based calendar month (`1..12`). */
export function shortMonth(monthNumber: number, language: Language = getLanguage()): string {
	return MONTHS[language][monthNumber - 1] ?? String(monthNumber);
}

/** `September`, of a 1-based calendar month (`1..12`). */
export function fullMonth(monthNumber: number, language: Language = getLanguage()): string {
	return MONTH_NAMES[language][monthNumber - 1] ?? String(monthNumber);
}

/** `5 Nov`, of a local midnight such as a chart's tick. */
export function dayOf(date: Date, language: Language = getLanguage()): string {
	return `${date.getDate()} ${MONTHS[language][date.getMonth()]}`;
}

/** The day `days` after `text` (before it, when negative), as ISO text. */
export function addDays(text: string, days: number): string {
	const [year, month, date] = parts(text);
	return new Date(Date.UTC(year, month - 1, date + days)).toISOString().slice(0, 10);
}

/** `October 2026`, of a month written `2026-10`. */
export function monthName(text: string, language: Language = getLanguage()): string {
	const [year, month] = parts(`${text}-01`);
	return `${MONTH_NAMES[language][month - 1]} ${year}`;
}

/** How many days from `first` to `last`, both ISO days: 1 from one day to the next. */
export function daysBetween(first: string, last: string): number {
	const [a, b] = [parts(first), parts(last)];
	return Math.round((Date.UTC(b[0], b[1] - 1, b[2]) - Date.UTC(a[0], a[1] - 1, a[2])) / 86_400_000);
}

/** Today in the reader's time zone, as `YYYY-MM-DD`. */
export function todayIso(now: Date = new Date()): string {
	return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

export interface TimestampOptions {
	language?: Language;
	timeZone?: string;
}

export interface RelativeAgeOptions extends TimestampOptions {
	now?: Date | number;
}

/** Format an ISO-8601 instant as `12 Oct 2026, 09:30` (in local time, or `timeZone` when given). */
export function formatTimestamp(iso: string, options: TimestampOptions = {}): string {
	const parsed = new Date(iso);
	if (Number.isNaN(parsed.getTime())) return iso;
	const language = options.language ?? getLanguage();
	if (options.timeZone) {
		const formatter = new Intl.DateTimeFormat('en-GB', {
			timeZone: options.timeZone,
			year: 'numeric',
			month: 'numeric',
			day: 'numeric',
			hour: '2-digit',
			minute: '2-digit',
			hourCycle: 'h23'
		});
		const byType = new Map(formatter.formatToParts(parsed).map((part) => [part.type, part.value]));
		const year = Number(byType.get('year'));
		const monthIndex = Number(byType.get('month')) - 1;
		const date = Number(byType.get('day'));
		const rawHour = byType.get('hour') ?? '00';
		const hour = rawHour === '24' ? '00' : rawHour.padStart(2, '0');
		const minute = (byType.get('minute') ?? '00').padStart(2, '0');
		return `${date} ${MONTHS[language][monthIndex]} ${year}, ${hour}:${minute}`;
	}
	const hour = String(parsed.getHours()).padStart(2, '0');
	const minute = String(parsed.getMinutes()).padStart(2, '0');
	return `${parsed.getDate()} ${MONTHS[language][parsed.getMonth()]} ${parsed.getFullYear()}, ${hour}:${minute}`;
}

/** Format a recent ISO-8601 instant concisely (`just now`, `5 min ago`, `2h ago`), falling back to
 * `formatTimestamp` after 24 hours or for future instants. */
export function formatRelativeAge(iso: string, options: RelativeAgeOptions = {}): string {
	const parsed = new Date(iso);
	if (Number.isNaN(parsed.getTime())) return iso;
	const language = options.language ?? getLanguage();
	const nowMs =
		options.now instanceof Date
			? options.now.getTime()
			: typeof options.now === 'number'
				? options.now
				: Date.now();
	const diffMs = nowMs - parsed.getTime();
	if (diffMs < 0 || diffMs >= 86_400_000) {
		return formatTimestamp(iso, { language, timeZone: options.timeZone });
	}
	if (diffMs < 60_000) {
		return language === 'it' ? 'adesso' : 'just now';
	}
	if (diffMs < 3_600_000) {
		const minutes = Math.floor(diffMs / 60_000);
		return language === 'it' ? `${minutes} min fa` : `${minutes} min ago`;
	}
	const hours = Math.floor(diffMs / 3_600_000);
	return language === 'it' ? `${hours}h fa` : `${hours}h ago`;
}

/** Whether Gregorian `year` has 29 days in February. */
export function isLeapYear(year: number): boolean {
	return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

/** Number of days in Gregorian `month` (`1..12`) of `year`, or `0` for an invalid month. */
export function daysInIsoMonth(year: number, month: number): number {
	if (month < 1 || month > 12) return 0;
	if (month === 2) return isLeapYear(year) ? 29 : 28;
	return month === 4 || month === 6 || month === 9 || month === 11 ? 30 : 31;
}

/** True when `text` (ignoring surrounding whitespace) is a real calendar date `YYYY-MM-DD`. */
export function isIsoDate(text: string): boolean {
	const found = ISO_DAY.exec(text.trim());
	if (!found) return false;
	const year = Number(found[1]);
	const month = Number(found[2]);
	const date = Number(found[3]);
	return year >= 1 && date >= 1 && date <= daysInIsoMonth(year, month);
}

/** First day (`YYYY-MM-01`) of the month `back` calendar months before `through`. */
export function monthStartBack(through: string, back: number): string {
	if (!Number.isInteger(back)) {
		throw new RangeError(`Months back must be an integer: ${back}`);
	}
	const [year, month] = parts(through);
	if (month < 1 || month > 12) {
		throw new RangeError(`Not a day: ${JSON.stringify(through)}`);
	}
	const index = year * 12 + (month - 1) - back;
	const targetYear = Math.floor(index / 12);
	const targetMonth = (((index % 12) + 12) % 12) + 1;
	return `${String(targetYear).padStart(4, '0')}-${String(targetMonth).padStart(2, '0')}-01`;
}
