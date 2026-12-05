# ruff: noqa: INP001 -- standalone skill script, not an importable package
"""Capture Scrooge SPA screenshots and DOM telemetry across themes, viewports, IT, and 1-person.

Usage:
    ./uv run --with playwright python .agents/skills/scrooge-ui/scripts/capture_ui.py \
        --out /tmp/scrooge-ui-after --port 8769 [--baseline /tmp/scrooge-ui-baseline]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Page, sync_playwright

ROUTES: list[tuple[str, str]] = [
    ("overview", "/app"),
    ("investments", "/app/investments"),
    ("investments_payouts", "/app/investments?view=payouts"),
    ("cashflow", "/app/cashflow"),
    ("transactions", "/app/transactions"),
    ("accounts", "/app/accounts"),
    ("import", "/app/import"),
    ("settings_appearance", "/app/settings/appearance"),
    ("settings_rules", "/app/settings/rules"),
]

VIEWPORTS: list[tuple[str, int, int]] = [
    ("desktop", 1440, 900),
    ("mobile", 390, 844),
]

THEMES: list[tuple[str, str]] = [
    ("night", "dark"),
    ("alpine", "light"),
]

FOLD_ROUTES = {"overview", "investments", "cashflow", "transactions"}

SET_THEME_JS = """(pref) => {
    localStorage.setItem('scrooge-theme', pref);
    document.documentElement.setAttribute(
        'data-theme', pref === 'light' ? 'alpine' : 'night'
    );
}"""

TELEMETRY_JS = """() => {
    const doc = document.documentElement;
    const overflowX = doc.scrollWidth - window.innerWidth;
    const header = document.querySelector('header');
    const headerHeight = header ? Math.round(header.getBoundingClientRect().height) : 0;
    const h1s = Array.from(document.querySelectorAll('h1')).map(e => e.textContent?.trim());
    const smallTargets = [];
    if (window.innerWidth <= 420) {
        const sel = 'a, button, input, select, [role="button"], [role="radio"]';
        for (const el of document.querySelectorAll(sel)) {
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) continue;
            const style = getComputedStyle(el);
            if (style.visibility === 'hidden' || style.display === 'none') continue;
            if (r.height < 40 || r.width < 40) {
                smallTargets.push({
                    tag: el.tagName.toLowerCase(),
                    text: (el.getAttribute('aria-label') || el.textContent || '')
                        .trim().slice(0, 40),
                    w: Math.round(r.width),
                    h: Math.round(r.height),
                });
            }
        }
    }
    const imgsWithoutDims = Array.from(document.querySelectorAll('img')).filter(
        img => !img.getAttribute('width') || !img.getAttribute('height')
    ).length;
    return {
        scrollWidth: doc.scrollWidth,
        innerWidth: window.innerWidth,
        overflowX,
        scrollHeight: doc.scrollHeight,
        headerHeight,
        h1s,
        smallTargetsCount: smallTargets.length,
        smallTargetsSample: smallTargets.slice(0, 8),
        imgsWithoutDims,
        theme: doc.getAttribute('data-theme'),
    };
}"""


def _attach_error_listeners(page: Page) -> tuple[list[str], list[str]]:
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on(
        "console",
        lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
    )
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    return console_errors, page_errors


def _capture_matrix(browser: Browser, base_url: str, out_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for theme_name, pref_value in THEMES:
        for vp_name, width, height in VIEWPORTS:
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=2,
                color_scheme="dark" if pref_value == "dark" else "light",
            )
            page = ctx.new_page()
            console_errors, page_errors = _attach_error_listeners(page)
            page.goto(f"{base_url}/app", wait_until="networkidle")
            page.evaluate(SET_THEME_JS, pref_value)

            for route_key, path in ROUTES:
                console_errors.clear()
                page_errors.clear()
                page.goto(f"{base_url}{path}", wait_until="networkidle")
                page.evaluate(SET_THEME_JS, pref_value)
                page.wait_for_timeout(650)
                metrics = page.evaluate(TELEMETRY_JS)

                fname = f"{route_key}__{theme_name}__{vp_name}.png"
                page.screenshot(path=str(out_dir / fname), full_page=True)
                if route_key in FOLD_ROUTES and vp_name == "desktop":
                    fold = f"{route_key}__{theme_name}__{vp_name}_fold.png"
                    page.screenshot(path=str(out_dir / fold), full_page=False)
                rows.append(
                    {
                        "route": route_key,
                        "path": path,
                        "theme": theme_name,
                        "viewport": vp_name,
                        "screenshot": fname,
                        "console_errors": list(console_errors),
                        "page_errors": list(page_errors),
                        **metrics,
                    }
                )
            ctx.close()
    return rows


def _capture_single_person(
    browser: Browser, base_url: str, out_dir: Path, owner: str
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ctx = browser.new_context(
        viewport={"width": 1440, "height": 900},
        device_scale_factor=2,
        color_scheme="dark",
    )
    page = ctx.new_page()
    page.goto(f"{base_url}/app?owner={owner}", wait_until="networkidle")
    page.evaluate(SET_THEME_JS, "dark")
    targets = [
        ("overview_single", f"/app?owner={owner}"),
        ("investments_single", f"/app/investments?owner={owner}"),
        ("cashflow_single", f"/app/cashflow?owner={owner}"),
    ]
    for key, path in targets:
        page.goto(f"{base_url}{path}", wait_until="networkidle")
        page.wait_for_timeout(650)
        metrics = page.evaluate(TELEMETRY_JS)
        fname = f"{key}__night__desktop.png"
        page.screenshot(path=str(out_dir / fname), full_page=True)
        rows.append(
            {
                "route": key,
                "path": path,
                "theme": "night",
                "viewport": "desktop",
                "screenshot": fname,
                "console_errors": [],
                "page_errors": [],
                **metrics,
            }
        )
    ctx.close()
    return rows


def _capture_italian_mobile(browser: Browser, base_url: str, out_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=2,
        color_scheme="dark",
    )
    page = ctx.new_page()
    page.goto(f"{base_url}/app/settings/currencies", wait_until="networkidle")
    page.evaluate(SET_THEME_JS, "dark")

    it_radio = page.get_by_role("radio", name="IT · Italian")
    switched_it = False
    if it_radio.count() > 0:
        it_radio.click()
        page.wait_for_timeout(500)
        switched_it = True

    for key, path in [
        ("overview_it", "/app"),
        ("investments_it", "/app/investments"),
        ("cashflow_it", "/app/cashflow"),
    ]:
        page.goto(f"{base_url}{path}", wait_until="networkidle")
        page.wait_for_timeout(650)
        metrics = page.evaluate(TELEMETRY_JS)
        fname = f"{key}__night__mobile_fold.png"
        page.screenshot(path=str(out_dir / fname), full_page=False)
        rows.append(
            {
                "route": key,
                "path": path,
                "theme": "night",
                "viewport": "mobile",
                "screenshot": fname,
                "console_errors": [],
                "page_errors": [],
                **metrics,
            }
        )

    if switched_it:
        page.goto(f"{base_url}/app/settings/currencies", wait_until="networkidle")
        en_radio = page.get_by_role("radio", name="EN · Inglese")
        if en_radio.count() > 0:
            en_radio.click()
            page.wait_for_timeout(400)
    ctx.close()
    return rows


def _summarize(report: list[dict[str, Any]], baseline: Path | None) -> list[str]:
    baseline_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    if baseline and (baseline / "telemetry.json").exists():
        for item in json.loads((baseline / "telemetry.json").read_text()):
            baseline_map[(item["route"], item["theme"], item["viewport"])] = item

    lines: list[str] = []
    for row in report:
        flags: list[str] = []
        if row["overflowX"] > 0:
            flags.append(f"OVERFLOW_X={row['overflowX']}px")
        if row["console_errors"]:
            flags.append(f"CONSOLE_ERR={len(row['console_errors'])}")
        if row["page_errors"]:
            flags.append(f"PAGE_ERR={len(row['page_errors'])}")
        if row["imgsWithoutDims"] > 0:
            flags.append(f"IMGS_NO_DIMS={row['imgsWithoutDims']}")
        if len(row["h1s"]) != 1:
            flags.append(f"H1_COUNT={len(row['h1s'])}")
        base = baseline_map.get((row["route"], row["theme"], row["viewport"]))
        if base:
            flags.insert(0, f"hdr:{base['headerHeight']}->{row['headerHeight']}px")
            if row["viewport"] == "mobile":
                old_t = base["smallTargetsCount"]
                new_t = row["smallTargetsCount"]
                flags.insert(1, f"smallTargets:{old_t}->{new_t}")
        if flags:
            tag = f"[{row['route']} {row['theme']} {row['viewport']}]"
            lines.append(f"  {tag} {', '.join(flags)}")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture Scrooge SPA screenshots and telemetry.")
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument("--port", type=int, default=8769, help="scrooge serve port (default: 8769)")
    parser.add_argument("--owner", default="Lukas", help="Single-person owner for ?owner= checks")
    parser.add_argument("--baseline", type=Path, default=None, help="Optional baseline directory")
    args = parser.parse_args()

    base_url = f"http://127.0.0.1:{args.port}"
    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        report = [
            *_capture_matrix(browser, base_url, out_dir),
            *_capture_single_person(browser, base_url, out_dir, args.owner),
            *_capture_italian_mobile(browser, base_url, out_dir),
        ]
        browser.close()

    (out_dir / "telemetry.json").write_text(json.dumps(report, indent=2))
    sys.stdout.write(f"Captured {len(report)} screenshots into {out_dir}\n")
    for line in _summarize(report, args.baseline):
        sys.stdout.write(f"{line}\n")


if __name__ == "__main__":
    main()
