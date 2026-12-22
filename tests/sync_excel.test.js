// Run with node --test tests/sync_excel.test.js. No Drive or Sheets access.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

test("Sync Excel shares its cooldown and preserves managed sheets", () => {
  const props = new Map([["GAS_API_KEY", "test"], ["SOURCE_EXCEL_FILE_ID", "source"]]);
  const calls = [];
  let busy = false;
  let failRead = false;
  const raw = {
    getName: () => "To Do",
    getMaxRows: () => 2, getMaxColumns: () => 2,
    clearContents: () => calls.push("clear"),
    getRange: () => ({ setValues: () => calls.push("write") }),
  };
  const master = { getSheets: () => [raw], getSheetByName: () => null };
  const source = {
    getSheets: () => ["_Users", "_AuditLog", "_UptimeMeta", "_PortalContent",
      "DB_ToDo", "Uptime Terstruktur", "catatan uptime", "X_TERSTRUKTUR ", "To Do"]
      .map(name => ({
        getName: () => name, getLastRow: () => 1, getLastColumn: () => 1,
        getRange: () => ({ getValues() {
          if (failRead) throw Error("read failed");
          return [["value"]];
        } }),
      })),
  };
  const ctx = {
    PropertiesService: { getScriptProperties: () => ({
      getProperty: k => props.get(k), setProperty: (k,v) => props.set(k,v),
    }) },
    LockService: { getScriptLock: () => ({
      tryLock: () => !busy, releaseLock: () => calls.push("release"),
    }) },
    SpreadsheetApp: { getActiveSpreadsheet: () => master, openById: () => source,
      flush: () => calls.push("flush") },
    MimeType: { GOOGLE_SHEETS: "sheet" },
    Drive: { Files: { copy() { calls.push("copy"); return { id: "tmp" }; } } },
    DriveApp: { getFileById: id => ({ setTrashed: () => calls.push("trash " + id) }) },
    ContentService: { MimeType: { JSON: "json" },
      createTextOutput: s => ({ setMimeType: () => JSON.parse(s) }) },
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../apps_script/Code.gs"), "utf8"), ctx);
  const sync = role => ctx.doPost({ postData: { contents: JSON.stringify({
    api_key: "test", action: "syncExcel", actor: { username: "tester", role },
  }) } });
  assert.equal(sync("PIC").status, 403);
  busy = true;
  assert.equal(sync("Admin").status, 409);
  busy = false;
  const result = sync("Viewer");
  assert.equal(result.syncedCount, 1);
  assert.deepEqual(calls, ["copy","clear","write","flush","trash tmp","release"]);
  assert.deepEqual(sync("Admin"), { ok: true, skipped: true, last_sync: result.last_sync });
  assert.equal(ctx.runScheduledExcelSync().skipped, true);
  assert.deepEqual(calls.slice(6), ["release","release"]);
  const previous = String(Date.now() - 180000);
  props.set("LAST_EXCEL_SYNC_AT", previous);
  failRead = true;
  assert.equal(sync("Viewer").ok, false);
  assert.deepEqual(calls.slice(8), ["copy","trash tmp","release"]);
  assert.equal(props.get("LAST_EXCEL_SYNC_AT"), previous);
  failRead = false;
  assert.equal(sync("Admin").syncedCount, 1);
});
