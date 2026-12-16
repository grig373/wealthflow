"""Shared helpers for the WealthFlow browser tests (Playwright, phone-sized Chrome).

The app is served at http://localhost:8765/ from the site/ folder through Playwright routes,
Chart.js comes from node_modules, and Google Drive / the sync API are simulated in Python
with the same rules as apps-script/Code.gs.
"""
import json, os, sys, math, datetime, pathlib
from playwright.sync_api import sync_playwright

REPO = pathlib.Path(__file__).resolve().parents[1]
SITE = REPO / 'site'
FIXTURES = REPO / 'tests' / 'fixtures'
SHOTS = REPO / 'tests' / 'shots'
SHOTS.mkdir(parents=True, exist_ok=True)
CHART = (REPO / 'node_modules' / 'chart.js' / 'dist' / 'chart.umd.js').read_text(encoding='utf-8')
BASE = 'http://localhost:8765/'

errors = []
results = {}

def shot(name):
    return str(SHOTS / name)

def launch_browser(p):
    return p.chromium.launch(executable_path=os.environ.get('CHROME_PATH') or None, args=['--no-sandbox'])

def new_context(browser, **kw):
    kw.setdefault('viewport', {'width': 412, 'height': 915})
    kw.setdefault('device_scale_factor', 2)
    kw.setdefault('is_mobile', True)
    kw.setdefault('has_touch', True)
    kw.setdefault('service_workers', 'block')
    return browser.new_context(**kw)

def check(name, cond, detail=''):
    results[name] = bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name + (('  -> ' + str(detail)) if not cond and detail != '' else ''))

def _serve_site(route):
    path = route.request.url[len(BASE):].split('?')[0].split('#')[0]
    if path in ('', 'index.html'):
        target = SITE / 'index.html'
    else:
        target = SITE / path
    if not target.is_file():
        route.fulfill(status=404, body='not found')
        return
    ctype = {'.html': 'text/html', '.js': 'application/javascript', '.png': 'image/png',
             '.webmanifest': 'application/manifest+json'}.get(target.suffix, 'application/octet-stream')
    route.fulfill(status=200, content_type=ctype, body=target.read_bytes())

def setup(page):
    page.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    page.on('console', lambda m: errors.append('console.' + m.type + ': ' + m.text) if m.type == 'error' else None)
    page.route('https://cdn.jsdelivr.net/**', lambda r: r.fulfill(status=200, content_type='application/javascript', body=CHART))
    page.route('https://fonts.googleapis.com/**', lambda r: r.fulfill(status=200, content_type='text/css', body=''))
    page.route('https://fonts.gstatic.com/**', lambda r: r.abort())
    page.route(BASE + '**', _serve_site)

def confirm(page):
    page.wait_for_selector('#confirmModal:not(.hidden)')
    page.click('#confirmActionBtn')
    page.wait_for_timeout(150)

def st(page, expr):
    return page.evaluate(expr)

def add_account(page, name, bal, typ='banking'):
    page.evaluate("openAccountModal()")
    page.fill('#accName', name)
    page.select_option('#accType', typ)
    page.fill('#accBalance', str(bal))
    page.click('#accountForm button[type=submit]')
    page.wait_for_timeout(100)

def acc_id(page, name):
    return page.evaluate(f"state.accounts.find(a => a.name === {json.dumps(name)}).id")

def bal(page, name):
    return page.evaluate(f"state.accounts.find(a => a.name === {json.dumps(name)}).balance")

# ---------- simple in-page fake of google.script.run (one device) ----------
FAKE_GAS = """
window.__drive = window.__drive || { file: null, updatedAt: null, saves: 0, snapshots: 0 };
(function(){
  try { const saved = sessionStorage.getItem('__drive'); if (saved) window.__drive = JSON.parse(saved); } catch(e){}
  function persist(){ sessionStorage.setItem('__drive', JSON.stringify(window.__drive)); }
  function runner(){
    let ok = () => {}, fail = () => {};
    const r = {
      withSuccessHandler(f){ ok = f; return r; },
      withFailureHandler(f){ fail = f; return r; },
      loadCloudDatabase(){ setTimeout(() => {
        const d = window.__drive;
        ok(d.file ? { ok:true, found:true, data: JSON.parse(d.file), updatedAt: d.updatedAt } : { ok:true, found:false });
      }, 50); },
      saveCloudDatabase(str, snap){ setTimeout(() => {
        const d = window.__drive; d.file = str; d.updatedAt = new Date().toISOString(); d.saves++; if (snap) d.snapshots++;
        persist();
        ok({ ok:true, savedAt: d.updatedAt, snapshotName: snap ? 'snap.json' : null });
      }, 50); }
    };
    return r;
  }
  window.google = { script: { get run(){ return runner(); } } };
})();
"""

# ---------- shared fake Google Drive (several devices), same rules as Code.gs ----------
DRIVE = {'text': '', 'updated': None, 'snapshots': [], 'saves': 0, 'conflicts': 0, 'loads': 0}

def drive_call(method, args_json):
    args = json.loads(args_json)
    now = datetime.datetime.utcnow().isoformat() + 'Z'
    if method == 'load':
        DRIVE['loads'] += 1
        if not DRIVE['text'].strip():
            return json.dumps({'ok': True, 'found': False})
        return json.dumps({'ok': True, 'found': True, 'data': json.loads(DRIVE['text']), 'updatedAt': DRIVE['updated']})
    payload, snap, opts = args[0], args[1], (args[2] if len(args) > 2 else None) or {}
    parsed = json.loads(payload)
    current = json.loads(DRIVE['text']) if DRIVE['text'].strip() else None
    cur_rev = current.get('revision') or 0 if current else 0
    exp = opts.get('expectedRevision', None)
    if exp is not None and current is not None and exp != cur_rev:
        DRIVE['conflicts'] += 1
        return json.dumps({'ok': False, 'conflict': True, 'revision': cur_rev, 'data': current, 'updatedAt': DRIVE['updated']})
    if current is not None and opts.get('snapshotBefore'):
        DRIVE['snapshots'].append(('before-change', DRIVE['text']))
    parsed['revision'] = cur_rev + 1
    DRIVE['text'] = json.dumps(parsed)
    DRIVE['updated'] = now
    DRIVE['saves'] += 1
    if snap:
        DRIVE['snapshots'].append(('manual', DRIVE['text']))
    return json.dumps({'ok': True, 'savedAt': now, 'revision': parsed['revision'], 'snapshotName': 'x' if snap else None})

FAKE_GAS2 = """
(() => {
  function runner() {
    let ok = () => {}, fail = () => {};
    const call = (method, args) => window.__driveCall(method, JSON.stringify(args))
      .then(r => setTimeout(() => ok(JSON.parse(r)), 40))
      .catch(e => fail(e));
    const r = {
      withSuccessHandler(f) { ok = f; return r; },
      withFailureHandler(f) { fail = f; return r; },
      loadCloudDatabase() { call('load', []); },
      saveCloudDatabase(p, s, o) { call('save', [p, s, o === undefined ? null : o]); }
    };
    return r;
  }
  window.google = { script: { get run() { return runner(); } } };
})();
"""

def drive_db():
    return json.loads(DRIVE['text']) if DRIVE['text'].strip() else None

def new_device(browser, gas=True, w=412, h=915):
    c = new_context(browser, viewport={'width': w, 'height': h})
    if gas:
        c.expose_function('__driveCall', drive_call)
        c.add_init_script(FAKE_GAS2)
    pg = c.new_page(); setup(pg)
    pg.goto(BASE); pg.wait_for_timeout(700)
    return c, pg

def settle(pg, ms=1700):
    pg.wait_for_timeout(ms)

def add_expense(pg, amount, acc_name, note='', cat=None, date=None):
    pg.evaluate("openTransactionModal('expense')")
    pg.fill('#txAmount', str(amount))
    pg.select_option('#txAccount', acc_id(pg, acc_name))
    if cat: pg.click(f'#txCategoryPills button:has-text("{cat}")')
    if note: pg.fill('#txNote', note)
    if date: pg.evaluate(f"setTxDate('{date}')")
    pg.click('#txSubmitBtn'); pg.wait_for_timeout(120)

TOUCH_JS = """
(([sel, x0, y0, x1, y1, steps]) => {
  const el = typeof sel === 'string' ? document.querySelector(sel) : document.body;
  const mk = (x, y) => new Touch({ identifier: 1, target: el, clientX: x, clientY: y });
  el.dispatchEvent(new TouchEvent('touchstart', { touches: [mk(x0, y0)], changedTouches: [mk(x0, y0)], bubbles: true }));
  for (let i = 1; i <= steps; i++) {
    const x = x0 + (x1 - x0) * i / steps, y = y0 + (y1 - y0) * i / steps;
    el.dispatchEvent(new TouchEvent('touchmove', { touches: [mk(x, y)], changedTouches: [mk(x, y)], bubbles: true }));
  }
  el.dispatchEvent(new TouchEvent('touchend', { touches: [], changedTouches: [mk(x1, y1)], bubbles: true }));
})
"""

def swipe(pg, sel, x0, y0, x1, y1, steps=8):
    pg.evaluate(TOUCH_JS, [sel, x0, y0, x1, y1, steps])

def finish(label):
    real = [e for e in errors if 'net::ERR' not in e and 'Failed to load resource' not in e]
    print('JS errors:', real or 'none')
    fails = [k for k, v in results.items() if not v]
    print(f"{len(results) - len(fails)}/{len(results)} {label} checks passed")
    sys.exit(1 if fails or real else 0)
