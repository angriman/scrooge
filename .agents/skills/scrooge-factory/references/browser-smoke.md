# Phase 3: Fast Browser Smoke Verification Runbook

Run this checklist from the **parent chat turn** ONLY when `result.json` has
`status == "approved"` and `needs_browser_smoke == true` (i.e. `frontend/` files
were modified; pure Python `src/scrooge/web/` changes are verified by `tests/web/`).

Goal: **≤ 5 browser steps (~20–30 seconds)** — catch real runtime/render regressions
without duplicating what Vitest and `svelte-check` already prove deterministically.

## Steps

1. **Build SPA & synthetic dev database inside the run clone**:
   ```sh
   cd <run_dir>/repo && (cd frontend && npm run build) && make dev-db
   ```
   (Uses pre-installed `frontend/node_modules` offline; never touches `users/`.)

2. **Start `scrooge serve` as a background daemon** on `browser_smoke_port`
   (default `18766`) with `IsDaemon: true`, `WaitMsBeforeAsync: 2000`:
   ```sh
   cd <run_dir>/repo && ./uv run scrooge serve \
     --config output/dev/scrooge.yaml \
     --rules output/dev/rules.yaml \
     --instruments output/dev/instruments.yaml \
     --port 18766
   ```
   Record the `TaskId` so you always terminate it in Step 4.

3. **Delegate a lean single-pass check to Antigravity's `browser` subagent** (`Model: "flash"`):
   - Pass `http://127.0.0.1:18766/app` plus the specific affected route(s) from
     `result.json` (`browser_routes`).
   - Keep the prompt strictly focused:
     1. Open the affected route at desktop (`1440x900`), verify HTTP 200 and
        **zero** browser console errors or uncaught page exceptions.
     2. Verify the specific new/fixed UI behavior or DOM/ARIA state directly
        (prefer a single DOM inspection over exhaustive multi-step clicking;
        check at most 1 state transition if needed).
     3. **Skip Italian (IT) switching** — EN/IT key parity and translations are
        already verified deterministically by Vitest and the Invariants Reviewer.
     4. **Mobile viewport (`375x812`) is conditional** — include it ONLY when
        the issue specifically mentions mobile/phone layout, touch targets,
        headers, overflow, or chart responsiveness.
   - Wait for completion and verify against `BROWSER_HOST_FACTS`.

4. **Always stop the daemon immediately**:
   - Call `manage_task(Action="kill", TaskId="<server_task_id>")`.

5. **Record verdict**:
   - Pass -> record `"browser_smoke": {"passed": true, "routes": [...], "notes": "..."}`
     into `<run_dir>/result.json`, then run `factory_ctl.py publish-pr`.
   - Fail -> attach exact console/visual failure details and either run one
     targeted fix turn or publish as Draft (`status = "blocked"`).
