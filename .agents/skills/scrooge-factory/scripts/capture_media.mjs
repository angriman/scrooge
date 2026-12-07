#!/usr/bin/env node
/**
 * Headless Playwright + ffmpeg visual capture for Scrooge PR descriptions.
 *
 * Captures:
 *   1. `after.png`       — crisp 2x retina screenshot of the changed route/component
 *   2. `interaction.gif` — smooth 12fps two-pass palette-optimized animated GIF with a
 *                          visible cursor overlay when `plan.needs_video` is true
 *
 * Usage:
 *   node capture_media.mjs --url http://127.0.0.1:18766 --plan plan.json --out-dir ./media
 */

import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));

function parseArgs(argv) {
	const out = {};
	for (let i = 0; i < argv.length; i += 1) {
		const arg = argv[i];
		if (arg.startsWith('--')) {
			out[arg.slice(2)] = argv[i + 1];
			i += 1;
		}
	}
	return out;
}

function loadPlaywright(toolsDir) {
	const candidates = [
		toolsDir && path.join(toolsDir, 'node_modules', 'playwright'),
		path.resolve(SCRIPT_DIR, '..', '..', '..', 'state', 'scrooge-factory', 'tools', 'node_modules', 'playwright'),
		path.join(process.cwd(), '.agents', 'state', 'scrooge-factory', 'tools', 'node_modules', 'playwright')
	].filter(Boolean);
	for (const candidate of candidates) {
		if (fs.existsSync(candidate)) {
			return require(candidate);
		}
	}
	return require('playwright');
}

function findFfmpeg() {
	for (const candidate of ['/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg', 'ffmpeg']) {
		try {
			execFileSync(candidate, ['-version'], { stdio: 'ignore' });
			return candidate;
		} catch {
			// try next
		}
	}
	return null;
}

const CURSOR_INIT_SCRIPT = () => {
	const install = () => {
		if (document.getElementById('scrooge-capture-cursor')) return;
		const dot = document.createElement('div');
		dot.id = 'scrooge-capture-cursor';
		Object.assign(dot.style, {
			position: 'fixed',
			left: '-40px',
			top: '-40px',
			width: '18px',
			height: '18px',
			marginLeft: '-9px',
			marginTop: '-9px',
			borderRadius: '9999px',
			border: '2.5px solid #ef4444',
			background: 'rgba(239, 68, 68, 0.18)',
			boxShadow: '0 0 0 2px rgba(255, 255, 255, 0.75)',
			pointerEvents: 'none',
			zIndex: '2147483647',
			transition: 'transform 110ms ease-out'
		});
		document.documentElement.appendChild(dot);
		window.addEventListener(
			'mousemove',
			(e) => {
				dot.style.left = `${e.clientX}px`;
				dot.style.top = `${e.clientY}px`;
			},
			true
		);
		window.addEventListener(
			'mousedown',
			() => {
				dot.style.transform = 'scale(0.75)';
			},
			true
		);
		window.addEventListener(
			'mouseup',
			() => {
				dot.style.transform = 'scale(1)';
			},
			true
		);
	};
	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', install, { once: true });
	} else {
		install();
	}
};

async function moveToLocator(page, locator, warnings) {
	try {
		await locator.waitFor({ state: 'visible', timeout: 5000 });
		const box = await locator.boundingBox();
		if (box) {
			await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 12 });
			return box;
		}
	} catch (err) {
		warnings.push(`Selector not visible for move: ${err.message}`);
	}
	return null;
}

async function runAction(page, action, warnings, takeShot) {
	const type = action.type;
	if (type === 'wait') {
		await page.waitForTimeout(Math.min(Number(action.ms ?? 400), 3000));
		return;
	}
	if (type === 'screenshot') {
		if (takeShot) await takeShot();
		return;
	}
	if (type === 'resize') {
		await page.setViewportSize({
			width: Number(action.width ?? 1280),
			height: Number(action.height ?? 800)
		});
		await page.waitForTimeout(300);
		return;
	}
	if (type === 'scroll') {
		if (action.selector) {
			const loc = page.locator(action.selector).first();
			await loc.scrollIntoViewIfNeeded({ timeout: 5000 }).catch((e) => warnings.push(e.message));
		} else {
			await page.mouse.wheel(0, Number(action.y ?? 300));
		}
		await page.waitForTimeout(250);
		return;
	}
	if (type === 'press') {
		await page.keyboard.press(String(action.value ?? 'Escape'));
		await page.waitForTimeout(250);
		return;
	}
	if (!action.selector) return;
	const loc = page.locator(action.selector).first();
	if (type === 'hover') {
		const box = await moveToLocator(page, loc, warnings);
		if (!box) await loc.hover({ timeout: 5000 }).catch((e) => warnings.push(e.message));
		await page.waitForTimeout(Number(action.ms ?? 450));
		return;
	}
	if (type === 'click') {
		await moveToLocator(page, loc, warnings);
		await loc.click({ timeout: 5000 }).catch((e) => warnings.push(e.message));
		await page.waitForTimeout(Number(action.ms ?? 450));
		return;
	}
	if (type === 'fill') {
		await moveToLocator(page, loc, warnings);
		await loc.fill(String(action.value ?? ''), { timeout: 5000 }).catch((e) => warnings.push(e.message));
		await page.waitForTimeout(Number(action.ms ?? 300));
	}
}

function webmToGif(ffmpeg, webmPath, gifPath, width = 960, fps = 12) {
	const palettePath = `${gifPath}.palette.png`;
	try {
		execFileSync(
			ffmpeg,
			[
				'-y',
				'-i',
				webmPath,
				'-vf',
				`fps=${fps},scale=${width}:-1:flags=lanczos,palettegen=stats_mode=diff`,
				palettePath
			],
			{ stdio: 'pipe' }
		);
		execFileSync(
			ffmpeg,
			[
				'-y',
				'-i',
				webmPath,
				'-i',
				palettePath,
				'-lavfi',
				`fps=${fps},scale=${width}:-1:flags=lanczos [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=3`,
				'-loop',
				'0',
				gifPath
			],
			{ stdio: 'pipe' }
		);
	} finally {
		if (fs.existsSync(palettePath)) fs.unlinkSync(palettePath);
	}
}

async function takeTargetScreenshot(page, selector, outPath, fullPage, warnings) {
	if (selector) {
		try {
			const loc = page.locator(selector).first();
			await loc.waitFor({ state: 'visible', timeout: 4000 });
			await loc.screenshot({ path: outPath });
			return;
		} catch (err) {
			warnings.push(`Fallback to viewport screenshot (${selector}): ${err.message}`);
		}
	}
	await page.screenshot({ path: outPath, fullPage: Boolean(fullPage) });
}

async function measurePage(page, selectors, stepLabel) {
	const overflowX = await page.evaluate(
		() => document.documentElement.scrollWidth > document.documentElement.clientWidth
	);
	const elements = {};
	for (const sel of selectors) {
		try {
			const loc = page.locator(sel).first();
			const visible = await loc.isVisible({ timeout: 1000 });
			if (!visible) {
				elements[sel] = { visible: false };
				continue;
			}
			const box = await loc.boundingBox();
			const styles = await loc.evaluate((el) => {
				const cs = getComputedStyle(el);
				return {
					fontSize: cs.fontSize,
					color: cs.color,
					backgroundColor: cs.backgroundColor
				};
			});
			elements[sel] = {
				visible: true,
				x: box ? Math.round(box.x) : null,
				y: box ? Math.round(box.y) : null,
				width: box ? Math.round(box.width) : null,
				height: box ? Math.round(box.height) : null,
				...styles
			};
		} catch (err) {
			elements[sel] = { visible: false, error: err.message };
		}
	}
	return { step: stepLabel, overflowX, elements };
}

async function main() {
	const args = parseArgs(process.argv.slice(2));
	const baseUrl = (args.url || 'http://127.0.0.1:18766').replace(/\/$/, '');
	const outDir = path.resolve(args['out-dir'] || '.');
	const prefix = (args.prefix || 'after').replace(/[^a-zA-Z0-9_-]/g, '');
	fs.mkdirSync(outDir, { recursive: true });

	const plan = args.plan && fs.existsSync(args.plan) ? JSON.parse(fs.readFileSync(args.plan, 'utf-8')) : {};
	const route = String(plan.route || '/app').split(' ')[0];
	const targetUrl = route.startsWith('http') ? route : `${baseUrl}${route.startsWith('/') ? '' : '/'}${route}`;
	const viewport = {
		width: Number(plan.viewport?.width ?? 1280),
		height: Number(plan.viewport?.height ?? 800)
	};
	const waitFor = plan.wait_for || 'main';
	const screenshotSelector = plan.screenshot_selector || null;
	const measureSelectors = Array.isArray(plan.measure_selectors) ? plan.measure_selectors : [];
	const actions = Array.isArray(plan.actions) ? plan.actions : [];
	const needsVideo = Boolean(plan.needs_video && actions.length > 0);
	const screenshotCaption = plan.screenshot_caption || `Preview of ${route}`;
	const videoCaption = plan.video_caption || `Interaction demo on ${route}`;
	const theme = String(plan.theme || 'night').toLowerCase() === 'alpine' ? 'alpine' : 'night';
	const themePref = theme === 'alpine' ? 'light' : 'dark';
	const lang = String(plan.locale || 'en').toLowerCase().startsWith('it') ? 'it' : 'en';
	const browserLocale = lang === 'it' ? 'it-IT' : 'en-US';

	const { chromium } = loadPlaywright(args['tools-dir']);
	const browser = await chromium.launch({ headless: true });
	const consoleErrors = [];
	const warnings = [];
	const files = [];
	const measurements = [];

	const applyContextPrefs = async (ctx) => {
		await ctx.addInitScript((pref) => {
			try {
				localStorage.setItem('scrooge-theme', pref);
			} catch {
				// ignore storage errors on non-origin blank docs
			}
		}, themePref);
		if (lang === 'it') {
			await ctx.addCookies([{ name: 'scrooge_language', value: 'it', url: baseUrl }]);
		}
	};

	try {
		// 1. High-DPI static screenshot (+ optional DOM/bounding-box measurements per step)
		const shotCtx = await browser.newContext({
			viewport,
			deviceScaleFactor: 2,
			locale: browserLocale,
			colorScheme: themePref
		});
		await applyContextPrefs(shotCtx);
		const shotPage = await shotCtx.newPage();
		shotPage.on('console', (msg) => {
			if (msg.type() === 'error') consoleErrors.push(msg.text());
		});
		shotPage.on('pageerror', (err) => consoleErrors.push(err.message));

		await shotPage.goto(targetUrl, { waitUntil: 'networkidle', timeout: 20000 });
		await shotPage.locator(waitFor).first().waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});
		await shotPage.waitForTimeout(350);

		if (measureSelectors.length) {
			measurements.push(await measurePage(shotPage, measureSelectors, 'initial'));
		}

		const pngFilename = `${prefix}.png`;
		const pngPath = path.join(outDir, pngFilename);
		const hasExplicitShot = actions.some((a) => a.type === 'screenshot');
		let shotTaken = false;
		const captureNow = async () => {
			if (!shotTaken) {
				await takeTargetScreenshot(shotPage, screenshotSelector, pngPath, plan.full_page, warnings);
				shotTaken = true;
			}
		};
		if (hasExplicitShot || measureSelectors.length) {
			for (let idx = 0; idx < actions.length; idx += 1) {
				const action = actions[idx];
				await runAction(shotPage, action, warnings, captureNow);
				if (measureSelectors.length && action.type !== 'wait' && action.type !== 'screenshot') {
					const stepName = `${idx + 1}:${action.type}${action.selector ? `(${action.selector.slice(0, 40)})` : ''}`;
					measurements.push(await measurePage(shotPage, measureSelectors, stepName));
				}
				if (shotTaken && !measureSelectors.length) break;
			}
		}
		if (!shotTaken) {
			await captureNow();
		}
		files.push({
			kind: prefix === 'before' ? 'before' : 'screenshot',
			filename: pngFilename,
			path: pngPath,
			caption: screenshotCaption
		});
		await shotCtx.close();

		// 2. Smooth animated interaction GIF (when interaction actions are provided)
		if (needsVideo) {
			const ffmpeg = findFfmpeg();
			if (!ffmpeg) {
				warnings.push('ffmpeg not found; skipping animated interaction recording.');
			} else {
				const videoTmp = path.join(outDir, '_video_tmp');
				fs.mkdirSync(videoTmp, { recursive: true });
				const vidCtx = await browser.newContext({
					viewport,
					locale: browserLocale,
					colorScheme: themePref,
					recordVideo: { dir: videoTmp, size: viewport }
				});
				await applyContextPrefs(vidCtx);
				await vidCtx.addInitScript(CURSOR_INIT_SCRIPT);
				const vidPage = await vidCtx.newPage();
				await vidPage.goto(targetUrl, { waitUntil: 'networkidle', timeout: 20000 });
				await vidPage.locator(waitFor).first().waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});
				await vidPage.waitForTimeout(450);

				for (const action of actions) {
					if (action.type === 'screenshot') continue;
					await runAction(vidPage, action, warnings, null);
				}
				await vidPage.waitForTimeout(600);

				const videoHandle = vidPage.video();
				await vidCtx.close();
				const webmPath = videoHandle ? await videoHandle.path() : null;
				if (webmPath && fs.existsSync(webmPath)) {
					const gifPath = path.join(outDir, 'interaction.gif');
					webmToGif(ffmpeg, webmPath, gifPath, 960, 12);
					if (fs.statSync(gifPath).size > 4.5 * 1024 * 1024) {
						webmToGif(ffmpeg, webmPath, gifPath, 760, 10);
					}
					files.push({
						kind: 'video',
						filename: 'interaction.gif',
						path: gifPath,
						caption: videoCaption
					});
				}
				fs.rmSync(videoTmp, { recursive: true, force: true });
			}
		}
	} finally {
		await browser.close();
	}

	console.log(
		JSON.stringify(
			{ ok: true, url: targetUrl, files, measurements, console_errors: consoleErrors, warnings },
			null,
			2
		)
	);
}

main().catch((err) => {
	console.error(JSON.stringify({ ok: false, error: err.message }));
	process.exit(1);
});
