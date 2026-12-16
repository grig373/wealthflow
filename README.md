# WealthFlow

Personal finance app: banking and investment accounts, spending, budgets, daily interest, wealth over time.
It runs in two places that share one Google Drive file and merge with each other:

| Where | What | Sync |
|---|---|---|
| **GitHub Pages** (`site/`) | Installable app: home-screen icon, full screen, works offline, app lock | Through the **Sync API** (`apps-script/ApiCode.gs`, its own Apps Script project) |
| **Google Apps Script** (`apps-script/Index.html` + `Code.gs`) | The same app inside Apps Script, private to your Google account | Directly (`google.script.run`) |

Your data is **never stored in this repository**. It lives on your devices and in
`Google Drive / WealthFlow Backups / wealthflow_live_db.json` (plus automatic snapshots in the same folder).

## Folders

```
site/                 The live app published to GitHub Pages (built, don't edit by hand)
apps-script/          Index.html + Code.gs for the Apps Script app, ApiCode.gs for the Sync API project
src/index.src.html    The app's source
pwa/                  Manifest, service worker template and icons
tools/build.py        Builds site/ and apps-script/Index.html from src/
tests/                Browser tests (Playwright): 230+ checks on a phone-sized screen
.github/workflows/    Runs the tests on every change and publishes site/ only if they pass
```

## Updating

1. Replace the changed files (GitHub: **Add file → Upload files**, drag them in, **Commit changes**).
2. The **Actions** tab runs all tests (about 5–8 minutes).
   - Green: the new version goes live; installed apps show **"New version available · Update"**.
   - Red: nothing changes on the live site. Open the run, copy the failing lines and send them over.
3. If `apps-script/` files changed, paste them into the Apps Script project(s) too and deploy a new version.

**Roll back:** Actions → open an earlier green "Test and deploy WealthFlow" run → **Re-run all jobs**. That republishes that older version.

## For developers

```bash
npm install                     # Tailwind compiler + Chart.js for tests
python3 tools/build.py          # rebuild site/ and apps-script/Index.html after editing src/
pip install playwright && python -m playwright install chromium
python3 tests/run_all.py        # all suites
```
