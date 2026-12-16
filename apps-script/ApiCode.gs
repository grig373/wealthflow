/**
 * WealthFlow — Sync API (for the installable app on GitHub Pages)
 *
 * A separate Apps Script project from your WealthFlow app. It reads and writes the SAME Drive file
 * (WealthFlow Backups / wealthflow_live_db.json), so the Apps Script app and the installed app stay in sync.
 *
 * Deploy as a Web app with  Execute as: Me  and  Who has access: Anyone.
 * "Anyone" is needed because your phone's app calls it without a Google sign-in; every request
 * must carry your secret sync key, so without the key nobody can read or change anything.
 *
 * One-time setup: run createSyncKey() from the editor and copy the key from the log.
 */

const FOLDER_NAME = 'WealthFlow Backups';
const LIVE_FILE_NAME = 'wealthflow_live_db.json';
const SNAPSHOT_PREFIX = 'wealthflow_snapshot_';
const KEEP = { manual: 20, daily: 30, 'before-change': 10 };
const PROP_FILE_ID = 'WEALTHFLOW_LIVE_FILE_ID';
const PROP_LAST_DAILY = 'WEALTHFLOW_LAST_DAILY_SNAPSHOT';
const PROP_SYNC_KEY = 'WEALTHFLOW_SYNC_KEY';

/** Run once from the editor: creates your secret sync key and prints it in the log. */
function createSyncKey() {
  const key = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, '');
  PropertiesService.getScriptProperties().setProperty(PROP_SYNC_KEY, key);
  getFolder_(); // also asks for Drive permission
  Logger.log('Your WealthFlow sync key (keep it private):\n' + key);
  return key;
}

/** Shows the current key again if you need it for another device. */
function showSyncKey() {
  const key = PropertiesService.getScriptProperties().getProperty(PROP_SYNC_KEY);
  Logger.log(key ? 'Your WealthFlow sync key:\n' + key : 'No key yet: run createSyncKey first.');
}

/** Visiting the URL in a browser just confirms the API is running. It never returns data. */
function doGet() {
  return ContentService.createTextOutput('WealthFlow sync API is running.').setMimeType(ContentService.MimeType.TEXT);
}

function doPost(e) {
  let result;
  try {
    const req = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    const expected = PropertiesService.getScriptProperties().getProperty(PROP_SYNC_KEY);
    if (!expected) {
      result = { ok: false, error: 'Sync key not set up: run createSyncKey() in the Apps Script editor' };
    } else if (!req.key || !safeEquals_(String(req.key), expected)) {
      Utilities.sleep(800); // slows down guessing
      result = { ok: false, error: 'Wrong sync key' };
    } else if (req.action === 'load') {
      result = loadCloudDatabase();
    } else if (req.action === 'save') {
      result = saveCloudDatabase(req.payload, Boolean(req.createSnapshot), req.opts || {});
    } else {
      result = { ok: false, error: 'Unknown action' };
    }
  } catch (err) {
    result = { ok: false, error: 'Bad request: ' + (err && err.message ? err.message : err) };
  }
  return ContentService.createTextOutput(JSON.stringify(result)).setMimeType(ContentService.MimeType.JSON);
}

function safeEquals_(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/* ------------- same storage logic as the WealthFlow app's Code.gs ------------- */

function loadCloudDatabase() {
  try {
    const file = getLiveFile_(false);
    if (!file) return { ok: true, found: false };
    const text = file.getBlob().getDataAsString('UTF-8');
    if (!text || !text.trim()) return { ok: true, found: false };
    return { ok: true, found: true, data: JSON.parse(text), updatedAt: file.getLastUpdated().toISOString() };
  } catch (err) {
    return { ok: false, error: 'Drive read failed: ' + (err && err.message ? err.message : err) };
  }
}

function saveCloudDatabase(payloadStr, createSnapshot, opts) {
  opts = opts || {};
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(15000)) return { ok: false, error: 'Another save is still running, try again in a moment' };
  try {
    let parsed;
    try {
      parsed = JSON.parse(payloadStr);
    } catch (e) {
      return { ok: false, error: 'Refused to save: payload is not valid JSON' };
    }
    if (!parsed || parsed.app !== 'WealthFlow' || !Array.isArray(parsed.accounts) || !Array.isArray(parsed.transactions)) {
      return { ok: false, error: 'Refused to save: payload is not a WealthFlow database' };
    }

    const file = getLiveFile_(true);
    const currentText = file.getBlob().getDataAsString('UTF-8');
    let current = null;
    try {
      current = currentText && currentText.trim() ? JSON.parse(currentText) : null;
    } catch (e) {
      current = null;
    }
    const currentRev = current && isFinite(Number(current.revision)) && current.revision !== null ? Number(current.revision) : 0;

    const expected = opts.expectedRevision;
    if (expected !== undefined && expected !== null && current && Number(expected) !== currentRev) {
      return { ok: false, conflict: true, revision: currentRev, data: current, updatedAt: file.getLastUpdated().toISOString() };
    }

    if (currentText && currentText.trim()) {
      if (opts.snapshotBefore) createSnapshot_(currentText, 'before-change');
      const today = Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd');
      const props = PropertiesService.getUserProperties();
      if (props.getProperty(PROP_LAST_DAILY) !== today) {
        createSnapshot_(currentText, 'daily');
        props.setProperty(PROP_LAST_DAILY, today);
      }
    }

    parsed.revision = currentRev + 1;
    const out = JSON.stringify(parsed);
    file.setContent(out);

    let snapshotName = null;
    if (createSnapshot) snapshotName = createSnapshot_(out, 'manual');
    pruneSnapshots_();
    return { ok: true, savedAt: new Date().toISOString(), revision: parsed.revision, snapshotName: snapshotName };
  } catch (err) {
    return { ok: false, error: 'Drive save failed: ' + (err && err.message ? err.message : err) };
  } finally {
    lock.releaseLock();
  }
}

function getFolder_() {
  const it = DriveApp.getFoldersByName(FOLDER_NAME);
  while (it.hasNext()) {
    const f = it.next();
    if (!f.isTrashed()) return f;
  }
  return DriveApp.createFolder(FOLDER_NAME);
}

function getLiveFile_(createIfMissing) {
  const props = PropertiesService.getUserProperties();
  const savedId = props.getProperty(PROP_FILE_ID);
  if (savedId) {
    try {
      const f = DriveApp.getFileById(savedId);
      if (!f.isTrashed()) return f;
    } catch (e) {}
  }
  const folder = getFolder_();
  const it = folder.getFilesByName(LIVE_FILE_NAME);
  while (it.hasNext()) {
    const f = it.next();
    if (!f.isTrashed()) {
      props.setProperty(PROP_FILE_ID, f.getId());
      return f;
    }
  }
  if (!createIfMissing) return null;
  const created = folder.createFile(LIVE_FILE_NAME, '', MimeType.PLAIN_TEXT);
  props.setProperty(PROP_FILE_ID, created.getId());
  return created;
}

function snapshotKind_(name) {
  if (name.indexOf('_daily') !== -1) return 'daily';
  if (name.indexOf('_before-change') !== -1) return 'before-change';
  return 'manual';
}

function createSnapshot_(content, kind) {
  const stamp = Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd_HH-mm-ss');
  const name = SNAPSHOT_PREFIX + stamp + (kind === 'manual' ? '' : '_' + kind) + '.json';
  getFolder_().createFile(name, content, MimeType.PLAIN_TEXT);
  return name;
}

function pruneSnapshots_() {
  const groups = { manual: [], daily: [], 'before-change': [] };
  const it = getFolder_().getFiles();
  while (it.hasNext()) {
    const f = it.next();
    const name = f.getName();
    if (name.indexOf(SNAPSHOT_PREFIX) === 0 && !f.isTrashed()) groups[snapshotKind_(name)].push(f);
  }
  Object.keys(groups).forEach(function (kind) {
    const files = groups[kind];
    files.sort(function (a, b) { return b.getDateCreated().getTime() - a.getDateCreated().getTime(); });
    files.slice(KEEP[kind]).forEach(function (f) { f.setTrashed(true); });
  });
}
