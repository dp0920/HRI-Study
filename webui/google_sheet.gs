/**
 * Receives survey answers from the study app (webui/results.py) and appends them to this sheet.
 *
 * Setup (once):
 *  1. Make a Google Sheet. Extensions > Apps Script. Replace the code with this file.
 *  2. Change SECRET below to a long random string (it is like a password: keep it out of git).
 *  3. Deploy > New deployment > type "Web app". Execute as: Me. Who has access: Anyone.
 *     Authorise it, then copy the Web app URL (it ends in /exec).
 *  4. In the project folder, make google_sheet.json (it is git-ignored):
 *       {"url": "<the Web app URL>", "token": "<the same SECRET>"}
 *  5. Restart python -m webui. The Session panel shows "Google Sheet ✓" once a row has gone through.
 *
 * Each part goes to its own tab (Part A, Part B, Part C, Researcher log), made on first use.
 * New columns are added to the header row as needed, so the tabs never have to be set up by hand.
 * If you edit this script later, deploy a new version (Deploy > Manage deployments > edit > New version).
 */
const SECRET = 'CHANGE-ME-to-a-long-random-string';

function doPost(e) {
  let data;
  try {
    data = JSON.parse(e.postData.contents);
  } catch (err) {
    return reply({ ok: false, error: 'not JSON' });
  }
  if (SECRET.indexOf('CHANGE-ME') === 0) return reply({ ok: false, error: 'set SECRET in the Apps Script' });
  if (data.token !== SECRET) return reply({ ok: false, error: 'wrong token' });
  if (!data.sheet || !data.row || !data.columns) return reply({ ok: false, error: 'missing sheet, row or columns' });

  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const book = SpreadsheetApp.getActiveSpreadsheet();
    const sheet = book.getSheetByName(data.sheet) || book.insertSheet(data.sheet);
    let header = sheet.getLastColumn() ? sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0] : [];
    const missing = data.columns.filter((c) => header.indexOf(c) === -1);
    if (missing.length) {
      header = header.concat(missing);
      sheet.getRange(1, 1, 1, header.length).setValues([header]).setFontWeight('bold');
      sheet.setFrozenRows(1);
    }
    sheet.appendRow(header.map((c) => (c in data.row ? data.row[c] : '')));
    return reply({ ok: true });
  } finally {
    lock.releaseLock();
  }
}

function reply(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
