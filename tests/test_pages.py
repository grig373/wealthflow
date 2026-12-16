"""WealthFlow browser tests: installable app (GitHub Pages) – manifest, shortcuts, sync API, app lock, offline, updates."""
import json, threading, shutil, tempfile, functools, http.server, socketserver, pathlib
from harness import *

API_URL = 'https://script.google.com/macros/s/TESTAPI123/exec'
API_KEY = 'k' * 40
API_STATE = {'down': False}

def api_handler(route):
    """Simulates apps-script/ApiCode.gs doPost."""
    if API_STATE['down']:
        route.abort('internetdisconnected')
        return
    req = json.loads(route.request.post_data or '{}')
    if req.get('key') != API_KEY:
        body = {'ok': False, 'error': 'Wrong sync key'}
    elif req.get('action') == 'load':
        body = json.loads(drive_call('load', '[]'))
    elif req.get('action') == 'save':
        body = json.loads(drive_call('save', json.dumps([req.get('payload'), req.get('createSnapshot'), req.get('opts')])))
    else:
        body = {'ok': False, 'error': 'Unknown action'}
    route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

def pages_device(browser, connected=False):
    c = new_context(browser)
    c.route(API_URL, api_handler)
    if connected:
        c.add_init_script(f"if (!localStorage.getItem('wealthflow_sync')) localStorage.setItem('wealthflow_sync', JSON.stringify({{ url: '{API_URL}', key: '{API_KEY}' }}));")
    pg = c.new_page(); setup(pg)
    pg.goto(BASE); pg.wait_for_timeout(800)
    return c, pg

with sync_playwright() as p:
    browser = launch_browser(p)

    # ================= #29 installable app: manifest, icons, shortcuts =================
    manifest = json.loads((SITE / 'manifest.webmanifest').read_text())
    check('manifest: standalone app with name and start url', manifest['display'] == 'standalone' and manifest['short_name'] == 'WealthFlow' and manifest['start_url'].startswith('./'))
    check('manifest: 192/512 and maskable icons exist', all((SITE / i['src']).is_file() for i in manifest['icons']) and any(i.get('purpose') == 'maskable' for i in manifest['icons']))
    check('manifest: 3 shortcuts with icons', len(manifest['shortcuts']) == 3 and all((SITE / s['icons'][0]['src']).is_file() for s in manifest['shortcuts']))
    html = (SITE / 'index.html').read_text()
    check('page links the manifest', 'rel="manifest" href="manifest.webmanifest"' in html and "const BUILD_TARGET = 'pages'" in html)
    gas_html = (REPO / 'apps-script' / 'Index.html').read_text()
    check('Apps Script build has no PWA tags', 'manifest.webmanifest' not in gas_html and "const BUILD_TARGET = 'appsscript'" in gas_html)

    c = new_context(browser)
    pg = c.new_page(); setup(pg)
    pg.goto(BASE); pg.wait_for_timeout(800)
    pg.click('#demoBanner button'); confirm(pg)
    add_account(pg, 'Revolut', 100)
    pg.goto(BASE + '?action=income'); pg.wait_for_timeout(800)
    check('shortcut ?action=income opens New Entry (income)', pg.is_visible('#txModal') and st(pg, "state.modalTxType") == 'income')
    check('shortcut parameter removed from address', 'action=' not in pg.url)
    pg.keyboard.press('Escape')
    pg.click('#settingsBtn')
    check('Cloud sync setup shown outside Apps Script', pg.is_visible('#syncSetupCard') and pg.is_visible('#syncUrlInput'))
    pg.keyboard.press('Escape')
    c.close()

    # ================= #29 sync through the HTTPS sync API =================
    A, pa = pages_device(browser)
    pa.click('#demoBanner button'); confirm(pa)
    add_account(pa, 'Revolut', 1000)
    pa.click('#settingsBtn')
    pa.fill('#syncUrlInput', API_URL); pa.fill('#syncKeyInput', 'wrong-key-wrong-key-wrong-key')
    pa.click('#syncConnectBtn'); pa.wait_for_timeout(600)
    check('wrong key is refused', 'Wrong sync key' in pa.inner_text('#toast') and not st(pa, "Boolean(getSyncConfig())"))
    pa.fill('#syncKeyInput', API_KEY)
    pa.click('#syncConnectBtn'); settle(pa, 2200)
    check('connect with key: synced to Drive', st(pa, "Boolean(getSyncConfig())") and drive_db() and len(drive_db()['accounts']) == 1, DRIVE['saves'])
    check('connected state shown, key field cleared', pa.is_visible('#syncConnectedBox') and pa.input_value('#syncKeyInput') == '')
    check('status pill shows Drive', pa.inner_text('#cloudStatusText') == 'Drive')
    pa.keyboard.press('Escape')
    add_expense(pa, 15, 'Revolut', 'coffee via API'); settle(pa)
    check('edits upload through the API', any(t['note'] == 'coffee via API' for t in drive_db()['transactions']))
    B, pb = pages_device(browser, connected=True)
    check('second installed device pulls the data', st(pb, "state.transactions.some(t => t.note === 'coffee via API')") and abs(bal(pb, 'Revolut') - 985) < 1e-9)
    add_expense(pa, 5, 'Revolut', 'tea via API'); settle(pa)
    pb.evaluate("lastPullAt = 0; maybePullFromCloud()"); settle(pb, 900)
    check('resume-sync works through the API', st(pb, "state.transactions.some(t => t.note === 'tea via API')"))
    pb.click('#settingsBtn'); pb.click('#diagSection summary')
    check('diagnostics report the installed-app mode', 'Drive sync via API' in pb.inner_text('#diagBody'))
    pb.keyboard.press('Escape')
    # offline: saving keeps working and uploads when back online
    API_STATE['down'] = True
    add_expense(pb, 2, 'Revolut', 'offline snack'); settle(pb, 1800)
    check('offline edit kept on the device', st(pb, "state.transactions.some(t => t.note === 'offline snack')") and not any(t['note'] == 'offline snack' for t in drive_db()['transactions']))
    API_STATE['down'] = False
    pb.evaluate("window.dispatchEvent(new Event('online'))"); settle(pb, 2200)
    check('uploads after reconnecting', any(t['note'] == 'offline snack' for t in drive_db()['transactions']))
    pb.click('#settingsBtn'); pb.click('button:has-text("Disconnect")'); confirm(pb)
    check('disconnect forgets the key', not st(pb, "Boolean(getSyncConfig())") and pb.is_visible('#syncFormBox'))
    A.close(); B.close()

    # ================= #31 app lock =================
    c = new_context(browser)
    pg = c.new_page(); setup(pg)
    cdp = c.new_cdp_session(pg)
    cdp.send('WebAuthn.enable')
    auth = cdp.send('WebAuthn.addVirtualAuthenticator', {'options': {
        'protocol': 'ctap2', 'transport': 'internal', 'hasResidentKey': True,
        'hasUserVerification': True, 'isUserVerified': True, 'automaticPresenceSimulation': True}})
    pg.goto(BASE); pg.wait_for_timeout(700)
    pg.click('#demoBanner button'); confirm(pg)
    add_account(pg, 'Revolut', 500)
    pg.click('#settingsBtn')
    check('lock off by default', pg.is_visible('#lockOffBox') and not st(pg, "Boolean(getLockCfg())"))
    pg.click('button:has-text("Set up app lock")')
    pg.fill('#pinSetupInput', '2580'); pg.click('#pinSetupBtn'); pg.wait_for_timeout(150)
    pg.fill('#pinSetupInput', '1111'); pg.click('#pinSetupBtn'); pg.wait_for_timeout(300)
    check('mismatched PIN restarts', 'match' in pg.inner_text('#pinSetupPrompt') and not st(pg, "Boolean(getLockCfg())"))
    pg.fill('#pinSetupInput', '2580'); pg.click('#pinSetupBtn'); pg.wait_for_timeout(150)
    pg.fill('#pinSetupInput', '2580'); pg.click('#pinSetupBtn'); pg.wait_for_timeout(700)
    cfg = st(pg, "getLockCfg()")
    check('PIN saved as a salted hash (not the PIN)', cfg and cfg['pinLength'] == 4 and '2580' not in json.dumps(cfg) and len(cfg['pinHash']) > 30)
    pg.screenshot(path=shot('50_lock_settings.png'))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
    pg.reload(); pg.wait_for_timeout(800)
    check('locked on open', pg.is_visible('#lockScreen'))
    pg.screenshot(path=shot('51_lock_screen.png'))
    for d in '1234': pg.click(f'#lockScreen button:has-text("{d}")')
    pg.wait_for_timeout(700)
    check('wrong PIN rejected', pg.is_visible('#lockScreen') and 'Wrong PIN' in pg.inner_text('#lockError'))
    pg.wait_for_timeout(500)
    for d in '2580': pg.click(f'#lockScreen button:has-text("{d}")')
    pg.wait_for_timeout(800)
    check('right PIN unlocks', not pg.is_visible('#lockScreen'))
    # lock again after leaving the app (1 minute)
    pg.evaluate("lockState.hiddenAt = Date.now() - 120000; document.dispatchEvent(new Event('visibilitychange'))"); pg.wait_for_timeout(200)
    check('locks again after being away', pg.is_visible('#lockScreen'))
    pg.keyboard.type('2580'); pg.wait_for_timeout(800)
    check('keyboard PIN entry works', not pg.is_visible('#lockScreen'))
    pg.evaluate("lockState.hiddenAt = Date.now() - 20000; document.dispatchEvent(new Event('visibilitychange'))"); pg.wait_for_timeout(200)
    check('short absence does not lock (1 min setting)', not pg.is_visible('#lockScreen'))
    # shortcut while locked: opens after unlocking
    pg.goto(BASE + '?action=expense'); pg.wait_for_timeout(800)
    check('shortcut waits behind the lock', pg.is_visible('#lockScreen') and not pg.is_visible('#txModal'))
    pg.keyboard.type('2580'); pg.wait_for_timeout(900)
    check('shortcut opens after unlock', pg.is_visible('#txModal') and st(pg, "state.modalTxType") == 'expense')
    pg.keyboard.press('Escape')
    # fingerprint (virtual platform authenticator)
    pg.click('#settingsBtn'); pg.wait_for_timeout(300)
    check('fingerprint option offered', pg.is_visible('#lockBioAddBtn'))
    pg.click('#lockBioAddBtn'); pg.wait_for_timeout(800)
    check('fingerprint registered', bool(st(pg, "getLockCfg().credId")) and pg.inner_text('#lockBioState') == 'On')
    pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
    pg.reload(); pg.wait_for_timeout(1500)
    check('in a Chrome tab the fingerprint waits for a tap (keeps Chrome install working)',
          pg.is_visible('#lockScreen') and pg.is_visible('#lockBioHint') and not st(pg, "lockState.bioBusy"))
    pg.click('#lockBioBtn'); pg.wait_for_timeout(800)
    check('tapping the fingerprint button unlocks', not pg.is_visible('#lockScreen'))
    # from here on: behave like the installed app (display-mode: standalone)
    pg.add_init_script("""(() => { const orig = window.matchMedia.bind(window);
      window.matchMedia = q => /display-mode: standalone/.test(q) ? { matches: true, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} } : orig(q); })()""")
    pg.reload(); pg.wait_for_timeout(1500)
    check('installed app: fingerprint never opens by itself', pg.is_visible('#lockScreen') and pg.is_visible('#lockBioHint') and not st(pg, "lockState.bioBusy"))
    pg.click('#lockBioBtn'); pg.wait_for_timeout(800)
    check('installed app: tap fingerprint unlocks', not pg.is_visible('#lockScreen'))
    check('diagnostics would report home screen', st(pg, "isStandaloneApp()"))
    # Android: the fingerprint sheet hides the page while it's open. With "Immediately" that must not re-lock.
    SIM = """() => {
      if (window.__simVis) return;
      window.__simVis = true;
      let vis = 'visible';
      Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => vis });
      const fire = v => { vis = v; document.dispatchEvent(new Event('visibilitychange')); };
      for (const name of ['get', 'create']) {
        const orig = navigator.credentials[name].bind(navigator.credentials);
        navigator.credentials[name] = async (opts) => {
          fire('hidden');
          try { return await orig(opts); }
          finally { setTimeout(() => fire('visible'), 120); }
        };
      }
      window.__leaveApp = () => { fire('hidden'); setTimeout(() => fire('visible'), 50); };
    }"""
    pg.evaluate("setLockAfter(0)")
    pg.add_init_script(f"document.addEventListener('DOMContentLoaded', {SIM})")
    pg.reload(); pg.wait_for_timeout(1000)
    pg.click('#lockBioBtn'); pg.wait_for_timeout(800)
    check('Immediately + fingerprint: unlocks and stays unlocked', not pg.is_visible('#lockScreen'), st(pg, "lockState"))
    pg.wait_for_timeout(800)
    check('no re-lock loop after the fingerprint sheet closes', not pg.is_visible('#lockScreen'))
    pg.evaluate("removeBiometric()")
    pg.click('#settingsBtn'); pg.wait_for_timeout(300)
    pg.click('#lockBioAddBtn'); pg.wait_for_timeout(1200)
    check('setting up fingerprint with Immediately does not lock the app', bool(st(pg, "getLockCfg().credId")) and not pg.is_visible('#lockScreen'))
    pg.keyboard.press('Escape'); pg.wait_for_timeout(1800)
    pg.evaluate("__leaveApp()"); pg.wait_for_timeout(1200)
    check('really leaving the app still locks it (Immediately), no sheet by itself', pg.is_visible('#lockScreen') and not st(pg, "lockState.bioBusy"))
    pg.click('#lockBioBtn'); pg.wait_for_timeout(1200)
    check('fingerprint then unlocks it again', not pg.is_visible('#lockScreen'))
    # installed app + a Chrome tab open at the same time: each picks up the other's changes
    pg2 = c.new_page(); setup(pg2)
    pg2.goto(BASE); pg2.wait_for_timeout(1000)
    pg2.click('#lockBioBtn'); pg2.wait_for_timeout(800)
    n1 = st(pg, "state.transactions.length")
    pg2.evaluate("state.transactions.push({ id: 'tx_other_copy', type: 'expense', amount: 7, date: todayISO(), category: 'Dining', note: 'From the other copy', accountId: state.accounts[0].id, fromAccountId: null, toAccountId: null, updatedAt: nowISO() }); saveDatabaseToStorage({}); renderAll();")
    pg.wait_for_timeout(500)
    check('other open copy picks up a new entry without reload', st(pg, "state.transactions.some(t => t.id === 'tx_other_copy')") and st(pg, "state.transactions.length") == n1 + 1)
    pg.evaluate("state.transactions = state.transactions.filter(t => t.id !== 'tx_other_copy'); state.deleted.tx['tx_other_copy'] = nowISO(); saveDatabaseToStorage({}); renderAll();")
    pg2.wait_for_timeout(500)
    check('and a deletion travels back', not st(pg2, "state.transactions.some(t => t.id === 'tx_other_copy')"))
    pg2.evaluate("lockState.hiddenAt = Date.now() - 999999; document.dispatchEvent(new Event('visibilitychange'))"); pg2.wait_for_timeout(200)
    check('second copy locked', pg2.is_visible('#lockScreen'))
    saved_lock = st(pg, "getLockCfg()")
    pg.evaluate("saveLockCfg(null)"); pg2.wait_for_timeout(400)
    check('turning the lock off in one copy unlocks the other', not pg2.is_visible('#lockScreen'))
    pg.evaluate("cfg => saveLockCfg(cfg)", saved_lock)
    pg2.close()
    # a copy asleep in the background (no storage event) catches up when it comes back
    pg.evaluate("""() => { const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
      raw.transactions.push({ id: 'tx_while_asleep', type: 'expense', amount: 3, date: todayISO(), category: 'Dining', note: 'Saved while asleep', accountId: raw.accounts[0].id, fromAccountId: null, toAccountId: null, updatedAt: new Date().toISOString() });
      raw.lastSavedAt = new Date().toISOString();
      localStorage.setItem(STORAGE_KEY, JSON.stringify(raw)); }""")
    check('missed change not shown yet', not st(pg, "state.transactions.some(t => t.id === 'tx_while_asleep')"))
    pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); pg.wait_for_timeout(300)
    check('coming back to the screen picks up the saved change', st(pg, "state.transactions.some(t => t.id === 'tx_while_asleep')"))
    diag = "\n".join(st(pg, "buildDiagnosticsText().events"))
    check('diagnostics record launches with mode', '[launch] installed app' in diag and '[launch] browser tab' in diag, diag[-600:])
    # forgot PIN → reset device
    pg.evaluate("removeBiometric()"); pg.reload(); pg.wait_for_timeout(800)
    pg.click('#lockScreen button:has-text("Forgot PIN?")')
    check('forgot PIN explains reset', pg.is_visible('#confirmModal') and 'ALL data' in pg.inner_text('#confirmMessage'))
    pg.click('#confirmActionBtn'); pg.wait_for_timeout(1000)
    check('reset clears lock and local data', not pg.is_visible('#lockScreen') and not st(pg, "Boolean(getLockCfg())") and st(pg, "state.isSampleData"))
    c.close()

    # ================= #30 offline start + update prompt (real local server, service worker on) =================
    tmp = pathlib.Path(tempfile.mkdtemp())
    shutil.copytree(SITE, tmp / 'site')
    Handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp / 'site'))
    Handler.log_message = lambda *a: None
    httpd = socketserver.TCPServer(('127.0.0.1', 0), Handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f'http://localhost:{port}/'
    c = browser.new_context(viewport={'width': 412, 'height': 915}, is_mobile=True, has_touch=True)
    c.route('https://cdn.jsdelivr.net/**', lambda r: r.fulfill(status=200, content_type='application/javascript', body=CHART))
    c.route('https://fonts.googleapis.com/**', lambda r: r.fulfill(status=200, content_type='text/css', body=''))
    c.route('https://fonts.gstatic.com/**', lambda r: r.abort())
    pg = c.new_page()
    pg.on('pageerror', lambda e: errors.append('pageerror: ' + str(e)))
    pg.goto(url); pg.wait_for_timeout(600)
    pg.evaluate("navigator.serviceWorker.ready"); pg.wait_for_timeout(500)
    reloads = []
    pg.on('load', lambda: reloads.append(1))
    pg.reload(); pg.wait_for_timeout(800)
    check('service worker controls the app', st(pg, "Boolean(navigator.serviceWorker.controller)"))
    check('no reload loop on first install', len(reloads) == 1)
    c.set_offline(True)
    pg.reload(); pg.wait_for_timeout(1200)
    check('opens offline from cache', st(pg, "typeof state === 'object' && document.getElementById('heroNetWorth').textContent.includes('€')"))
    pg.screenshot(path=shot('52_offline.png'))
    c.set_offline(False)
    # publish a "new version": the app offers Update, which reloads into it
    sw_path = tmp / 'site' / 'sw.js'
    sw_path.write_text(sw_path.read_text().replace("const CACHE = 'wealthflow-", "const CACHE = 'wealthflow-next-"))
    pg.evaluate("navigator.serviceWorker.getRegistration().then(r => r.update())"); pg.wait_for_timeout(2500)
    check('new version offered', 'New version' in pg.inner_text('#toast') and pg.is_visible('#toastAction'))
    before = len(reloads)
    pg.click('#toastAction'); pg.wait_for_timeout(2500)
    check('Update reloads into the new version', len(reloads) > before and 'wealthflow-next-' in ''.join(st(pg, "caches.keys()")))
    c.close()
    httpd.shutdown()
    browser.close()

finish('installable app')
