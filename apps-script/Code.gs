/**
 * WealthFlow — Google Apps Script backend
 *
 * Serves Index.html and keeps your database in your own Google Drive:
 *   WealthFlow Backups / wealthflow_live_db.json                    live copy, auto-synced
 *   WealthFlow Backups / wealthflow_snapshot_<date>.json            "Backup to Drive Now" (newest 20 kept)
 *   WealthFlow Backups / wealthflow_snapshot_<date>_daily.json      automatic, first save of each day (newest 30 kept)
 *   WealthFlow Backups / wealthflow_snapshot_<date>_before-change.json
 *                                                                   automatic, before Start Fresh / Replace import / Restore (newest 10 kept)
 *
 * Same folder and file names as the previous version, so existing data and snapshots are picked up as-is.
 * Deploy as a Web app with  Execute as: Me  and  Who has access: Only myself.
 */

const FOLDER_NAME = 'WealthFlow Backups';
const LIVE_FILE_NAME = 'wealthflow_live_db.json';
const SNAPSHOT_PREFIX = 'wealthflow_snapshot_';
const KEEP = { manual: 20, daily: 30, 'before-change': 10 };
const PROP_FILE_ID = 'WEALTHFLOW_LIVE_FILE_ID';
const PROP_LAST_DAILY = 'WEALTHFLOW_LAST_DAILY_SNAPSHOT';

function doGet() {
  return HtmlService.createHtmlOutputFromFile('Index')
    .setTitle('WealthFlow')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1.0, viewport-fit=cover')
    .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.DEFAULT);
}

/** Called by the app on startup and by "Restore from Drive". */
function loadCloudDatabase() {
  try {
    const file = getLiveFile_(false);
    if (!file) return { ok: true, found: false };
    const text = file.getBlob().getDataAsString('UTF-8');
    if (!text || !text.trim()) return { ok: true, found: false };
    return {
      ok: true,
      found: true,
      data: JSON.parse(text),
      updatedAt: file.getLastUpdated().toISOString()
    };
  } catch (err) {
    return { ok: false, error: 'Drive read failed: ' + (err && err.message ? err.message : err) };
  }
}

/**
 * Called by auto-sync (createSnapshot = false) and "Backup to Drive Now" (createSnapshot = true).
 * opts.expectedRevision: the Drive revision the app last saw. If Drive has moved on (another device saved),
 *   nothing is written and the current Drive copy is returned so the app can merge and retry.
 *   (-1 means "I have never seen Drive"; omitted = old app version, no check.)
 * opts.snapshotBefore: keep a copy of the current Drive file before overwriting it.
 */
function saveCloudDatabase(payloadStr, createSnapshot, opts) {
  opts = opts || {};
  const lock = LockService.getUserLock();
  if (!lock.tryLock(15000)) {
    return { ok: false, error: 'Another save is still running, try again in a moment' };
  }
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
      return {
        ok: false,
        conflict: true,
        revision: currentRev,
        data: current,
        updatedAt: file.getLastUpdated().toISOString()
      };
    }

    // Safety copies of what is about to be replaced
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

/* ----------------------------- helpers ----------------------------- */

function getFolder_() {
  // Searches your whole Drive (like the previous version), so a moved folder is still found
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
    } catch (e) {
      // file was deleted: fall through and look it up by name
    }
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

/** Optional: run this once from the editor to grant Drive permission before first use. */
function authorize() {
  getFolder_();
  Logger.log('WealthFlow can access Drive. Folder: ' + FOLDER_NAME);
}
