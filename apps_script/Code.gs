/**
 * ============================================================================
 * DCP PORTAL — GOOGLE APPS SCRIPT BACKEND API (v2.0 — FastAPI Integration)
 * Dept. IT DCP · Divisi IT Application Services (APS) BNI
 * ============================================================================
 * Perubahan dari v1 (WCS Activity Hub):
 *   1. Mendukung autentikasi server-to-server via `api_key` (Script Property
 *      `GAS_API_KEY`) untuk server FastAPI, tanpa menghapus dukungan `token` lama.
 *   2. RBAC tetap dijaga per request menggunakan `actor` dari session FastAPI
 *      (atau `session` dari token cache).
 *   3. `handleGetDashboard_` mendukung filter year="Semua" / "ALL", mengirim
 *      `nextMeeting` dari List Meeting, `promosiDone`, dan `srLastSync`.
 *   4. `handleSaveToDo_` mendukung quick-status update (`inlineField: "status"`)
 *      serta menyimpan tanggal sebagai Date object via `parseDateForSheet_`.
 *   5. Mendukung endpoint opsional `getPublicPortal` dari sheet `_PortalContent`.
 *   6. Mempertahankan 100% parser & formula-preservation 78 sheet asli.
 *
 * CARA UPDATE DEPLOYMENT:
 *   1. Buka Google Sheets -> Extensions -> Apps Script -> paste isi file ini ke Code.gs.
 *   2. Buka Project Settings (ikon roda gigi) -> Script Properties -> tambahkan:
 *        Key   : GAS_API_KEY
 *        Value : (samakan persis dengan nilai GAS_API_KEY di file .env FastAPI)
 *      (Pastikan AUTH_SALT, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD tetap ada).
 *   3. Klik Deploy -> Manage deployments -> ikon pensil (Edit) -> Version: "New version" -> Deploy.
 * ============================================================================
 */

const CONFIG = {
  APP_NAME: "DCP Portal API",
  APP_VERSION: "2.0.0-dcp",
  TOKEN_TTL_SECONDS: 28800, // 8 jam
  SHEET_USERS: "_Users",
  SHEET_AUDIT: "_AuditLog",
  SHEET_PORTAL_CONTENT: "_PortalContent",
  TODO_READ_SOURCE_MAP: {
    "To Do": "To Do_terstruktur",
    "To Do BNI Direct Cash": "To Do BNI Direct Cash_terstruktur",
    "To Do BNI Direct Bisnis": "To Do BNI Direct Bisnis_terstruktur",
    "To Do TB": "To Do TB_terstruktur",
    "To Do SWMP - App lain": "To Do SWMP - App lain_terstruktur",
  },
  SHEET_MEETING: "List Meeting",
  SHEET_TICKET: "List Ticket",
  SHEET_TICKET_READ: "List Ticket_terstruktur",
  SHEET_SLA: "SLA BNIDirect",
  SHEET_SLA_READ: "SLA BNIDirect_terstruktur",
  SHEET_SR_IFM: "Data SR IFM",
  SHEET_SR_RAW: "Raw data SR IFM",
  SHEET_SR_ASSIGNED: "List SR Assigned",
  SHEET_SR_CLOSED: "List SR Closed",
  SHEET_SR_COUNT: "Count List SR",
  SHEET_SR_NON_PROD: "SR - Perubahan pada Non Product",
  SHEET_SR_TEST_NON_PROD: "SR - Pengujian Perubahan pada N",
  SHEET_SR_PROD: "SR - Perubahan Pada Production",
  SHEET_REF_SR_MR: "List referensi SR MR",
  SHEET_BA_DEPLOY: "BA Deployment",
  SHEET_UPTIME: "Uptime Terstruktur",
  SHEET_UPTIME_READ: "Uptime_terstruktur",
  SHEET_UPTIME_CATATAN: "catatan uptime",
  SHEET_UPTIME_META: "_UptimeMeta",
  SHEET_CAPACITY: "Capacity Planning",
  SHEET_HANDOVER: "Handover Terstruktur",
  SHEET_OFI: "OFI",

  MONTH_NAMES: [
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
  ],
  TODO_CATEGORIES: [
    "To Do",
    "To Do BNI Direct Cash",
    "To Do BNI Direct Bisnis",
    "To Do CXO",
    "To Do TB",
    "To Do SWMP - App lain",
  ],
  ANNUAL_SHEETS: [
    "Project 2023",
    "Project 2024",
    "Project 2025",
    "Project 2026",
    "IR 2023",
    "IR 2024",
    "IR 2025",
    "IR 2026",
    "MR 2023",
    "MR 2024",
    "MR 2025",
    "SR 2026",
    "Aktifitas 2023",
    "Join 2023",
  ],
  DASHBOARD_YEARS: [2023, 2024, 2025, 2026],
};

/**
 * Jalankan fungsi ini SEKALI dari editor Apps Script bila sheet sistem belum dibuat.
 */
function setupSystemSheets() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();

  // 1. Sheet _Users
  let userSheet = ss.getSheetByName(CONFIG.SHEET_USERS);
  if (!userSheet) {
    const adminUsername = getScriptSecret_("DEFAULT_ADMIN_USERNAME");
    const adminPassword = getScriptSecret_("DEFAULT_ADMIN_PASSWORD");
    const props = PropertiesService.getScriptProperties();
    const picUsername = props.getProperty("DEFAULT_PIC_USERNAME");
    const picPassword = props.getProperty("DEFAULT_PIC_PASSWORD");

    userSheet = ss.insertSheet(CONFIG.SHEET_USERS);
    userSheet.appendRow([
      "user_id",
      "username",
      "password_hash",
      "nama_lengkap",
      "role",
      "status",
      "last_login",
    ]);
    userSheet.appendRow([
      "USR-001",
      adminUsername,
      hashPassword_(adminPassword),
      "Admin Dept. IT DCP",
      "Admin",
      "Active",
      "",
    ]);
    if (picUsername && picPassword) {
      userSheet.appendRow([
        "USR-002",
        picUsername,
        hashPassword_(picPassword),
        "PIC Dept. IT DCP",
        "PIC",
        "Active",
        "",
      ]);
    }
    userSheet.hideSheet();
  }

  // 2. Sheet _AuditLog
  let auditSheet = ss.getSheetByName(CONFIG.SHEET_AUDIT);
  if (!auditSheet) {
    auditSheet = ss.insertSheet(CONFIG.SHEET_AUDIT);
    auditSheet.appendRow([
      "log_id",
      "timestamp",
      "username",
      "action",
      "target_sheet",
      "record_id",
      "summary_change",
    ]);
    auditSheet.hideSheet();
  }

  // 3. Sheet DB_ToDo
  let todoSheet = ss.getSheetByName(CONFIG.SHEET_TODO_DB);
  if (!todoSheet) {
    todoSheet = ss.insertSheet(CONFIG.SHEET_TODO_DB);
    todoSheet.appendRow([
      "id",
      "category",
      "year",
      "tanggal",
      "nama_aktifitas",
      "status",
      "tanggal_done",
      "pic",
      "keterangan",
      "updated_at",
    ]);
  }

  Logger.log("Setup DCP Portal API selesai!");
}

// ============================================================================
// HTTP ENTRYPOINTS
// ============================================================================

function doGet(e) {
  return jsonResponse_({
    ok: true,
    service: CONFIG.APP_NAME,
    version: CONFIG.APP_VERSION,
    message:
      "Gunakan HTTP POST dengan payload JSON (Content-Type: text/plain;charset=utf-8).",
  });
}

function doPost(e) {
  try {
    if (!e || !e.postData || !e.postData.contents) {
      return jsonResponse_({
        ok: false,
        status: 400,
        error: "Payload kosong.",
      });
    }

    const req = JSON.parse(e.postData.contents);
    const action = req.action;

    if (!action) {
      return jsonResponse_({
        ok: false,
        status: 400,
        error: "Parameter 'action' wajib diisi.",
      });
    }

    const hasValidApiKey = verifyApiKey_(req);
    const configuredKey =
      PropertiesService.getScriptProperties().getProperty("GAS_API_KEY");

    // Login: wajib cocok jika request membawa api_key; jika SPA lama login tanpa api_key,
    // izinkan lewat validasi username + password + AUTH_SALT agar project lama tetap bisa masuk.
    if (action === "login") {
      if (req.api_key !== undefined && configuredKey && !hasValidApiKey) {
        return jsonResponse_({
          ok: false,
          status: 401,
          error: "API Key tidak valid.",
        });
      }
      return jsonResponse_(handleLogin_(req));
    }

    // Autentikasi server-to-server (FastAPI api_key) ATAU legacy session token
    let session = null;
    if (hasValidApiKey) {
      session = buildActorSession_(req.actor);
    } else {
      session = verifyToken_(req.token);
    }

    if (!session) {
      return jsonResponse_({
        ok: false,
        status: 401,
        error: "API Key atau sesi tidak valid.",
      });
    }

    switch (action) {
      case "syncExcel":
        requireRole_(session, ["Admin", "Viewer"]);
        return jsonResponse_(syncFromReadOnlyExcel_(null, session.username));
      case "ping":
        return jsonResponse_({
          ok: true,
          service: CONFIG.APP_NAME,
          version: CONFIG.APP_VERSION,
        });
      case "logout":
        return jsonResponse_(handleLogout_(req.token, session));
      case "me":
        return jsonResponse_({ ok: true, user: session });
      case "getPublicPortal":
        return jsonResponse_(handleGetPublicPortal_());
      case "getDashboard":
        return jsonResponse_(handleGetDashboard_(req));
      case "getToDo":
        return jsonResponse_(handleGetToDo_(req));
      case "saveToDo":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleSaveToDo_(req, session)));
      case "deleteToDo":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleDeleteToDo_(req, session)));
      case "getMeetings":
        return jsonResponse_(handleGetMeetings_(req));
      case "saveMeeting":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleSaveMeeting_(req, session)));
      case "deleteMeeting":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteMeeting_(req, session)),
        );
      case "getActivities":
        return jsonResponse_(handleGetActivities_(req));
      case "getActivitiesByYear":
        return jsonResponse_(handleGetActivitiesByYear_(req));
      case "saveActivity":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleSaveActivity_(req, session)),
        );
      case "deleteActivity":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteActivity_(req, session)),
        );
      case "getSheetRecords":
        return jsonResponse_(handleGetSheetRecords_(req));
      case "getAllAnnualSheets":
        return jsonResponse_(handleGetAllAnnualSheets_());
      case "getTicketsAndSla":
        return jsonResponse_(handleGetTicketsAndSla_());
      case "saveTicket":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleSaveTicket_(req, session)));
      case "deleteTicket":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteTicket_(req, session)),
        );
      case "saveSla":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleSaveSla_(req, session)));
      case "deleteSla":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleDeleteSla_(req, session)));
      case "getSrIfm":
        return jsonResponse_(handleGetSrIfm_());
      case "saveSrIfm":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleSaveSrIfm_(req, session)));
      case "deleteSrIfm":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleDeleteSrIfm_(req, session)));
      case "getReferensiAndBa":
        return jsonResponse_(handleGetReferensiAndBa_());
      case "saveReferensiSr":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleSaveReferensiSr_(req, session)),
        );
      case "deleteReferensiSr":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteReferensiSr_(req, session)),
        );
      case "saveBaDeployment":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleSaveBaDeployment_(req, session)),
        );
      case "deleteBaDeployment":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteBaDeployment_(req, session)),
        );
      case "getUptime":
        return jsonResponse_(handleGetUptime_());
      case "saveUptime":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleSaveUptime_(req, session)));
      case "deleteUptime":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteUptime_(req, session)),
        );
      case "saveUptimeSubCategory":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleSaveUptimeSubCategory_(req, session)),
        );
      case "deleteUptimeSubCategory":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteUptimeSubCategory_(req, session)),
        );
      case "saveCatatanUptime":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleSaveCatatanUptime_(req, session)),
        );
      case "deleteCatatanUptime":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteCatatanUptime_(req, session)),
        );
      case "getCapacity":
        return jsonResponse_(handleGetCapacity_());
      case "saveCapacity":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleSaveCapacity_(req, session)),
        );
      case "deleteCapacity":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteCapacity_(req, session)),
        );
      case "getHandover":
        return jsonResponse_(handleGetHandover_());
      case "saveHandover":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleSaveHandover_(req, session)),
        );
      case "toggleHandoverStatus":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleToggleHandoverStatus_(req, session)),
        );
      case "deleteHandover":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleDeleteHandover_(req, session)),
        );
      case "getOfi":
        return jsonResponse_(handleGetOfi_());
      case "saveOfi":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleSaveOfi_(req, session)));
      case "toggleOfiStatus":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(
          withLock_(() => handleToggleOfiStatus_(req, session)),
        );
      case "deleteOfi":
        requireRole_(session, ["Admin", "PIC"]);
        return jsonResponse_(withLock_(() => handleDeleteOfi_(req, session)));

      case "saveSheetRecord":
      case "deleteSheetRecord":
        throw makeError_(
          403,
          "Sheet Project, IR, MR, & SR bersifat Read-Only karena terhubung rumus dari sheet Activity. Silakan edit data di menu Activity & Deployment.",
        );
      case "manageUsers":
        requireRole_(session, ["Admin"]);
        return jsonResponse_(withLock_(() => handleManageUsers_(req, session)));
      case "getAuditLog":
        requireRole_(session, ["Admin"]);
        return jsonResponse_(handleGetAuditLog_(req));
      default:
        return jsonResponse_({
          ok: false,
          status: 404,
          error: "Action tidak dikenal: " + action,
        });
    }
  } catch (err) {
    return jsonResponse_({
      ok: false,
      status: err.statusCode || 500,
      error: err.message || String(err),
    });
  }
}

// ============================================================================
// SERVER API KEY & AUTHENTICATION
// ============================================================================

function constantTimeEquals_(a, b) {
  const s1 = String(a || "");
  const s2 = String(b || "");
  if (!s1 || s1.length !== s2.length) return false;
  let diff = 0;
  for (let i = 0; i < s1.length; i++) {
    diff |= s1.charCodeAt(i) ^ s2.charCodeAt(i);
  }
  return diff === 0;
}

function verifyApiKey_(req) {
  if (!req || !req.api_key) return false;
  const expected =
    PropertiesService.getScriptProperties().getProperty("GAS_API_KEY");
  if (!expected) return false;
  return constantTimeEquals_(req.api_key, expected);
}

function buildActorSession_(actor) {
  if (actor && typeof actor === "object" && actor.username) {
    return {
      user_id: String(actor.user_id || ""),
      username: String(actor.username || "fastapi-service"),
      nama_lengkap: String(
        actor.nama_lengkap || actor.username || "Tim Dept. IT DCP",
      ),
      role: String(actor.role || "Viewer"),
    };
  }
  return {
    user_id: "SYSTEM",
    username: "fastapi-server",
    nama_lengkap: "FastAPI Service",
    role: "Viewer",
  };
}

function handleLogin_(req) {
  const username = String(req.username || "")
    .trim()
    .toLowerCase();
  const password = String(req.password || "");

  if (!username || !password) {
    return {
      ok: false,
      status: 400,
      error: "Username dan password wajib diisi.",
    };
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.SHEET_USERS);
  if (!sheet) {
    return {
      ok: false,
      status: 500,
      error: "Sheet _Users belum dibuat. Jalankan setupSystemSheets().",
    };
  }

  const data = sheet.getDataRange().getValues();
  const inputHash = hashPassword_(password);

  for (let i = 1; i < data.length; i++) {
    const [userId, rowUser, rowHash, nama, role, status] = data[i];
    if (String(rowUser).trim().toLowerCase() === username) {
      if (String(status).trim().toLowerCase() !== "active") {
        return {
          ok: false,
          status: 403,
          error: "Akun Anda dinonaktifkan. Hubungi Admin.",
        };
      }
      if (String(rowHash).trim() !== inputHash) {
        return {
          ok: false,
          status: 401,
          error: "Username atau password salah.",
        };
      }

      const sessionObj = {
        user_id: userId,
        username: rowUser,
        nama_lengkap: nama,
        role: role,
      };

      let token = "";
      if (!req.stateless) {
        token = Utilities.getUuid();
        CacheService.getScriptCache().put(
          "SESSION_" + token,
          JSON.stringify(sessionObj),
          CONFIG.TOKEN_TTL_SECONDS,
        );
      }

      sheet.getRange(i + 1, 7).setValue(nowIso_());
      writeAudit_(
        rowUser,
        "LOGIN",
        CONFIG.SHEET_USERS,
        userId,
        "Login berhasil",
      );

      return { ok: true, token: token, user: sessionObj };
    }
  }

  return {
    ok: false,
    status: 401,
    error: "Username tidak terdaftar atau password salah.",
  };
}

function handleLogout_(token, session) {
  if (token) {
    CacheService.getScriptCache().remove("SESSION_" + token);
  }
  writeAudit_(
    session.username,
    "LOGOUT",
    CONFIG.SHEET_USERS,
    session.user_id || "-",
    "Logout",
  );
  return { ok: true };
}

function handleManageUsers_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.SHEET_USERS);
  const op = req.op || "list";
  const data = sheet.getDataRange().getValues();

  if (op === "list") {
    const users = [];
    for (let i = 1; i < data.length; i++) {
      if (!data[i][0]) continue;
      users.push({
        user_id: data[i][0],
        username: data[i][1],
        nama_lengkap: data[i][3],
        role: data[i][4],
        status: data[i][5],
        last_login: formatDateCell_(data[i][6]),
      });
    }
    return { ok: true, users: users };
  }

  const u = req.userData || {};
  if (op === "create") {
    const uname = String(u.username || "")
      .trim()
      .toLowerCase();
    if (!uname || !u.password || !u.nama_lengkap) {
      throw makeError_(
        400,
        "Username, password, dan nama lengkap wajib diisi.",
      );
    }
    for (let i = 1; i < data.length; i++) {
      if (String(data[i][1]).trim().toLowerCase() === uname) {
        throw makeError_(409, "Username sudah terdaftar.");
      }
    }
    const newId = "USR-" + String(data.length).padStart(3, "0");
    sheet.appendRow([
      newId,
      uname,
      hashPassword_(String(u.password)),
      String(u.nama_lengkap).trim(),
      u.role === "Admin" ? "Admin" : "Viewer",
      u.status || "Active",
      "",
    ]);
    writeAudit_(
      session.username,
      "CREATE_USER",
      CONFIG.SHEET_USERS,
      newId,
      "Tambah user: " + uname,
    );
    return { ok: true, user_id: newId };
  }

  if (op === "update") {
    const targetId = String(u.user_id || "").trim();
    for (let i = 1; i < data.length; i++) {
      if (String(data[i][0] || "").trim() === targetId) {
        if (u.nama_lengkap)
          sheet.getRange(i + 1, 4).setValue(String(u.nama_lengkap).trim());
        if (u.role)
          sheet
            .getRange(i + 1, 5)
            .setValue(u.role === "Admin" ? "Admin" : "Viewer");
        if (u.status)
          sheet.getRange(i + 1, 6).setValue(String(u.status).trim());
        if (u.password && String(u.password).length > 0) {
          sheet.getRange(i + 1, 3).setValue(hashPassword_(String(u.password)));
        }
        const summary = u.password
          ? "Reset password & update user: " + data[i][1]
          : "Update user: " + data[i][1];
        writeAudit_(
          session.username,
          "UPDATE_USER",
          CONFIG.SHEET_USERS,
          targetId,
          summary,
        );
        return { ok: true };
      }
    }
    throw makeError_(404, "User tidak ditemukan.");
  }

  if (op === "delete") {
    const targetId = String(u.user_id || req.user_id || "").trim();
    if (!targetId) {
      throw makeError_(400, "User ID wajib diisi.");
    }
    if (String(session.user_id || "").trim() === targetId) {
      throw makeError_(400, "Anda tidak dapat menghapus akun Anda sendiri.");
    }
    for (let i = 1; i < data.length; i++) {
      if (String(data[i][0] || "").trim() === targetId) {
        const uname = String(data[i][1] || targetId);
        sheet.deleteRow(i + 1);
        writeAudit_(
          session.username,
          "DELETE_USER",
          CONFIG.SHEET_USERS,
          targetId,
          "Hapus user: " + uname,
        );
        return { ok: true, user_id: targetId };
      }
    }
    throw makeError_(404, "User tidak ditemukan.");
  }

  throw makeError_(400, "Operasi manageUsers tidak valid.");
}

function handleGetAuditLog_(req) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.SHEET_AUDIT);
  if (!sheet) {
    return { ok: true, exists: false, items: [] };
  }
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return { ok: true, exists: true, items: [] };
  }

  const limit = Math.min(
    2000,
    Math.max(50, Number((req && req.limit) || 1000)),
  );
  const totalDataRows = lastRow - 1;
  const startRow = totalDataRows > limit ? lastRow - limit + 1 : 2;
  const numRows = lastRow - startRow + 1;
  const rows = sheet.getRange(startRow, 1, numRows, 7).getValues();

  const items = [];
  for (let i = rows.length - 1; i >= 0; i--) {
    const [logId, ts, uname, act, targetSheet, recId, summary] = rows[i];
    if (!logId && !ts && !uname && !act) continue;
    items.push({
      log_id: String(logId || ""),
      timestamp: formatDateCell_(ts),
      username: String(uname || ""),
      action: String(act || ""),
      target_sheet: String(targetSheet || ""),
      record_id: String(recId || ""),
      summary_change: String(summary || ""),
    });
  }

  return { ok: true, exists: true, items: items };
}

// ============================================================================
// PORTAL PUBLIK OPSIONAL (_PortalContent)
// ============================================================================

function handleGetPublicPortal_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const out = {
    ok: true,
    last_updated: formatWibDate_(new Date(), true) + " WIB",
  };

  const contentSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_PORTAL_CONTENT,
  );
  if (!contentSheet || contentSheet.getLastRow() < 2) {
    return out;
  }

  const rows = contentSheet
    .getRange(
      2,
      1,
      contentSheet.getLastRow() - 1,
      Math.min(10, Math.max(9, contentSheet.getLastColumn())),
    )
    .getValues();
  const articles = [];
  const maint = [];
  for (let i = 0; i < rows.length; i++) {
    const [
      cid,
      tipe,
      judul,
      slug,
      ringkasan,
      isi,
      gambarUrl,
      tanggal,
      statusPub,
      author,
    ] = rows[i];
    if (
      !judul ||
      String(statusPub || "")
        .trim()
        .toLowerCase() === "draft"
    )
      continue;
    const tLow = String(tipe || "")
      .trim()
      .toLowerCase();
    const tglStr = formatDateOnly_(tanggal);
    if (tLow === "maintenance" || tLow === "jadwal") {
      maint.push({
        id: String(cid || "MNT-" + (i + 1)),
        title: String(judul),
        date: tglStr,
        summary: String(ringkasan || isi || ""),
        status: String(statusPub || "Terjadwal"),
      });
    } else if (
      tLow === "berita" ||
      tLow === "edukasi" ||
      tLow === "rilis" ||
      tLow === "kabar"
    ) {
      articles.push({
        id: String(cid || "KBR-" + (i + 1)),
        category: String(tipe || "Kabar"),
        title: String(judul),
        slug: String(slug || "kabar-" + (i + 1)),
        summary: String(ringkasan || ""),
        body: String(isi || ringkasan || ""),
        image: String(gambarUrl || ""),
        date: tglStr,
        author: String(author || "Tim Dept. IT DCP"),
      });
    }
  }
  if (articles.length > 0) out.kabar_articles = articles;
  if (maint.length > 0) out.maintenance_schedules = maint;
  return out;
}

// ============================================================================
// MODUL 1: DASHBOARD OVERVIEW
// ============================================================================

function handleGetDashboard_(req) {
  const rawYear = String(req.year || "").trim();
  const isAllYears =
    rawYear.toLowerCase() === "semua" || rawYear.toUpperCase() === "ALL";
  const allDashYears = CONFIG.DASHBOARD_YEARS.slice();
  const curYear = new Date().getFullYear();
  if (allDashYears.indexOf(curYear) === -1) allDashYears.push(curYear);
  const targetYears = isAllYears
    ? allDashYears.reverse()
    : [Number(rawYear) || curYear];
  const todoYearFilter = isAllYears ? "ALL" : String(targetYears[0]);
  const actLimit = Math.min(200, Math.max(6, Number(req.activityLimit) || 6));

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);

  const activities = [];
  targetYears.forEach((yrNum) => {
    const yStr = String(yrNum);
    for (let m = CONFIG.MONTH_NAMES.length - 1; m >= 0; m--) {
      const sheet = findActivityMonthSheet_(
        ss,
        CONFIG.MONTH_NAMES[m],
        yStr,
        sheetMap,
      );
      if (!sheet) continue;

      const res = readActivitySheet_(sheet, sheet.getName());
      const sheetItems = res.items || [];
      for (let j = sheetItems.length - 1; j >= 0; j--) {
        const item = sheetItems[j];
        item.tahun = yrNum;
        activities.push(item);
      }
    }
  });

  const todoRes = handleGetToDo_(
    { category: "ALL", year: todoYearFilter },
    ss,
    sheetMap,
  );
  const activeTodosYear = (todoRes.items || []).filter(
    (t) => t.status === "In Progress",
  );

  const meetRes = handleGetMeetings_({}, ss, sheetMap);
  const allMeetings = meetRes.items || [];
  const meetingsYear = isAllYears
    ? allMeetings
    : allMeetings.filter(
        (m) => extractTodoYear_(null, m.tanggal) === todoYearFilter,
      );
  const nextMeeting = allMeetings.length > 0 ? allMeetings[0] : {};

  let totalDowntime = 0;
  const downtimeByApp = {
    xpora: 0,
    gbonline: 0,
    cxo: 0,
    edc: 0,
    dashboard_bg: 0,
    bau: 0,
  };
  const statusMap = {};
  const typeMap = { CR: 0, MR: 0, IR: 0, Aktifitas: 0 };
  let promoCount = 0;
  let promoDoneCount = 0;

  activities.forEach((a) => {
    totalDowntime += Number(a.downtime_total || 0);
    if (a.downtime) {
      Object.keys(downtimeByApp).forEach((appKey) => {
        downtimeByApp[appKey] += Number(a.downtime[appKey] || 0);
      });
    }
    const st = a.status || "Lainnya";
    statusMap[st] = (statusMap[st] || 0) + 1;
    const nm = String(a.nama_aktifitas || "").toLowerCase();
    const cr = String(a.no_cr_ir || "").toLowerCase();
    let isPromo = false;
    if (nm.includes("cr") || cr.includes("cr")) {
      typeMap.CR++;
      isPromo = true;
    } else if (nm.includes("mr") || cr.includes("mr")) {
      typeMap.MR++;
      isPromo = true;
    } else if (nm.includes("ir") || cr.includes("ir")) {
      typeMap.IR++;
      isPromo = true;
    } else {
      typeMap.Aktifitas++;
    }

    if (isPromo) {
      promoCount++;
      if (String(st).toLowerCase().indexOf("done") !== -1) {
        promoDoneCount++;
      }
    }
  });

  let srAssigned = 0;
  let srClosed = 0;
  const sAss = findSheetByNameFlexible_(ss, "List SR Assigned", sheetMap);
  const sCls = findSheetByNameFlexible_(ss, "List SR Closed", sheetMap);
  if (sAss) srAssigned = Math.max(0, sAss.getLastRow() - 1);
  if (sCls) srClosed = Math.max(0, sCls.getLastRow() - 1);

  return {
    ok: true,
    period: isAllYears ? "Semua Tahun" : "Tahun " + targetYears[0],
    year: isAllYears ? "Semua" : targetYears[0],
    srLastSync: "Live · Google Sheets",
    kpi: {
      totalPromotions: promoCount,
      promosiDone: promoDoneCount,
      totalActivities: activities.length,
      totalDowntimeSec: totalDowntime,
      downtimeByApp: downtimeByApp,
      todoInProgress: activeTodosYear.length,
      totalMeetings: meetingsYear.length,
      srAssigned: srAssigned,
      srClosed: srClosed,
    },
    charts: {
      activityByType: [
        { name: "Promosi CR", value: typeMap.CR },
        { name: "Promosi MR", value: typeMap.MR },
        { name: "Promosi IR", value: typeMap.IR },
        { name: "Aktifitas", value: typeMap.Aktifitas },
      ],
      statusBreakdown: Object.keys(statusMap).map((k) => ({
        name: k,
        value: statusMap[k],
      })),
    },
    recentActivities: activities.slice(0, actLimit),
    activeTodos: activeTodosYear,
    nextMeeting: nextMeeting,
  };
}

// ============================================================================
// MODUL 2: TO-DO MULTI-APLIKASI
// ============================================================================

function todoColumns_(headers) {
  const keys = headers.map((v) => normHeaderKey_(v).replace(/[^a-z0-9]/g, ""));
  // Kolom opsional yang tidak ada tetap kosong, tanpa mengambil kolom tetangga.
  const index = (...names) => keys.findIndex((key) => names.includes(key));
  return {
    tanggal: index("tanggal", "tgl", "tanggalmulai", "tglmulai", "date"),
    nama: index("namaaktifitas", "namaaktivitas", "aktifitas", "aktivitas", "kegiatan", "todo"),
    status: index("status"),
    done: index("tanggaldone", "tgldone", "tanggalselesai", "tglselesai", "donedate"),
    pic: index("pic", "penanggungjawab"),
    ket: index("keterangan", "ket", "catatan", "remarks"),
  };
}

function handleGetToDo_(req, optSs, optSheetMap) {
  const ss = optSs || SpreadsheetApp.getActiveSpreadsheet();
  const category = req.category === "To Do App lain"
    ? "To Do SWMP - App lain"
    : req.category || "ALL";
  const year = req.year ? String(req.year) : "ALL";
  if (category !== "ALL") {
    requireAllowedTodoSheet_(category);
  }

  const targetSheets = category === "ALL" ? CONFIG.TODO_CATEGORIES : [category];

  const items = [];
  const inProgress = [];

  targetSheets.forEach((sheetName) => {
    const readSheetName =
      (CONFIG.TODO_READ_SOURCE_MAP && CONFIG.TODO_READ_SOURCE_MAP[sheetName]) ||
      sheetName;
    const sheet = optSheetMap
      ? findSheetByNameFlexible_(ss, readSheetName, optSheetMap)
      : ss.getSheetByName(readSheetName);
    if (!sheet) return;

    const lastRow = sheet.getLastRow();
    if (lastRow < 2) return;

    const rows = sheet.getRange(1, 1, lastRow, sheet.getLastColumn()).getValues();
    const col = todoColumns_(rows[0]);
    if (col.nama < 0) {
      console.warn("Header Nama Aktifitas tidak ditemukan di " + readSheetName);
      return;
    }
    for (let i = 1; i < rows.length; i++) {
      const row = rows[i];
      const tanggalRaw = row[col.tanggal];
      const nama = row[col.nama];
      if (!nama && !tanggalRaw) continue;

      const rowNumber = i + 1;
      const tanggal = formatDateOnly_(tanggalRaw);
      const tglDoneRaw = row[col.done];
      const tanggalDone = tglDoneRaw instanceof Date
        ? formatDateOnly_(tglDoneRaw)
        : String(tglDoneRaw ?? "").trim();
      const status = normalizeTodoStatus_(row[col.status]);

      const startYear = extractTodoYear_(tanggalRaw, tanggal);
      const doneYear = extractTodoYear_(tglDoneRaw, tanggalDone);
      const itemYear =
        status === "Done" && doneYear
          ? doneYear
          : startYear || String(new Date().getFullYear());

      const item = {
        id: sheetName + "::" + rowNumber,
        category: sheetName,
        year: itemYear,
        start_year: startYear,
        done_year: doneYear,
        tanggal: tanggal,
        nama_aktifitas: String(nama || ""),
        status: status,
        tanggal_done: tanggalDone,
        pic: String(row[col.pic] ?? ""),
        keterangan: String(row[col.ket] ?? ""),
      };

      if (item.status === "In Progress") {
        inProgress.push(item);
      }

      if (
        year === "ALL" ||
        item.year === year ||
        startYear === year ||
        doneYear === year
      ) {
        items.push(item);
      }
    }
  });

  return {
    ok: true,
    categories: CONFIG.TODO_CATEGORIES,
    inProgress: inProgress,
    items: items,
  };
}
// ============================================================================
// BATCH SYNC: EXCEL READ-ONLY MENTOR -> GOOGLE SHEET MASTER (ONE-WAY)
// ============================================================================

const SYNC_SKIP_SHEETS = [
  "_Users",
  "_AuditLog",
  "_UptimeMeta",
  "_PortalContent",
  "DB_ToDo",
  "To Do_terstruktur",
  "Uptime Terstruktur",
  "catatan uptime",
];

/**
 * Uji coba awal khusus tab To Do (jalankan dari editor Apps Script untuk tes).
 */
function testSyncToDoOnly() {
  return syncFromReadOnlyExcel_(CONFIG.TODO_CATEGORIES);
}

/**
 * Sync penuh untuk Time-driven Trigger (semua tab selain SYNC_SKIP_SHEETS).
 */
function runScheduledExcelSync() {
  return syncFromReadOnlyExcel_(null);
}

function syncFromReadOnlyExcel_(onlySheetNames, username) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) {
    throw makeError_(409, "Proses lain masih berjalan.");
  }
  let tempFileId = null;

  try {
    // Periksa di dalam lock agar dua pemicu tidak memulai konversi bersamaan.
    const props = PropertiesService.getScriptProperties();
    const lastSync = Number(props.getProperty("LAST_EXCEL_SYNC_AT"));
    if (!onlySheetNames && lastSync && Date.now() - lastSync < 180000) {
      return { ok: true, skipped: true, last_sync: new Date(lastSync).toISOString() };
    }
    const excelFileId = getScriptSecret_("SOURCE_EXCEL_FILE_ID");
    const masterSs = SpreadsheetApp.getActiveSpreadsheet();
    const skipSet = Object.create(null);
    SYNC_SKIP_SHEETS.forEach((n) => {
      skipSet[n.trim().toLowerCase()] = true;
    });

    const allowSet =
      onlySheetNames && onlySheetNames.length
        ? onlySheetNames.reduce((acc, n) => {
            acc[n.trim().toLowerCase()] = true;
            return acc;
          }, Object.create(null))
        : null;

    // 1. Konversi sementara file .xlsx read-only ke Google Sheets via Drive API (v3 / v2)
    const copyMeta = {
      name: "_TEMP_SYNC_" + Date.now(),
      mimeType: MimeType.GOOGLE_SHEETS,
    };
    const copied = Drive.Files.copy(copyMeta, excelFileId, {
      supportsAllDrives: true,
    });
    tempFileId = copied.id;

    const srcSs = SpreadsheetApp.openById(tempFileId);
    const srcSheets = srcSs.getSheets();
    const masterMap = buildSheetMap_(masterSs);
    let syncedCount = 0;

    // 2. Salin isi tiap tab raw memakai clearContents() + setValues() agar formula tidak #REF!
    for (let i = 0; i < srcSheets.length; i++) {
      const srcSheet = srcSheets[i];
      const name = srcSheet.getName();
      const norm = name.trim().toLowerCase();

      if (skipSet[norm] || norm.endsWith("_terstruktur")) continue;
      if (allowSet && !allowSet[norm]) continue;

      const lastRow = srcSheet.getLastRow();
      const lastCol = srcSheet.getLastColumn();
      let dstSheet = findSheetByNameFlexible_(masterSs, name, masterMap);
      if (!dstSheet) {
        dstSheet = masterSs.insertSheet(name);
      }

      // Hanya hapus isi sel (jangan deleteSheet) supaya referensi formula tetap hidup
      const values = lastRow && lastCol
        ? srcSheet.getRange(1, 1, lastRow, lastCol).getValues()
        : [];

      if (lastRow > 0 && lastCol > 0) {
        if (dstSheet.getMaxRows() < lastRow) {
          dstSheet.insertRowsAfter(
            dstSheet.getMaxRows(),
            lastRow - dstSheet.getMaxRows(),
          );
        }
        if (dstSheet.getMaxColumns() < lastCol) {
          dstSheet.insertColumnsAfter(
            dstSheet.getMaxColumns(),
            lastCol - dstSheet.getMaxColumns(),
          );
        }
      }
      dstSheet.clearContents();
      if (values.length) dstSheet.getRange(1, 1, lastRow, lastCol).setValues(values);
      syncedCount++;
    }

    // 3. Paksa hitung ulang seluruh tab formula (*_terstruktur)
    SpreadsheetApp.flush();
    const completed = Date.now();
    if (!onlySheetNames) props.setProperty("LAST_EXCEL_SYNC_AT", String(completed));
    writeAudit_(
      username || "system",
      "SYNC_EXCEL",
      "ALL",
      "BATCH",
      "Sync " + syncedCount + " tab dari Excel read-only",
    );
    return { ok: true, syncedCount, last_sync: new Date(completed).toISOString() };
  } finally {
    // 4. Hapus file sementara di Drive agar tidak menumpuk
    if (tempFileId) {
      try {
        DriveApp.getFileById(tempFileId).setTrashed(true);
      } catch (e) {}
    }
    lock.releaseLock();
  }
}

function handleSaveToDo_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const d = req.data || {};
  const todayWib = formatWibDate_(new Date(), false);

  // Mode quick-status update dari tombol checklist tanpa menimpa nama aktifitas/PIC/keterangan
  if (d.id && String(d.id).includes("::") && req.inlineField === "status") {
    const parts = String(d.id).split("::");
    const sheetName = parts[0];
    const rowNum = Number(parts[1]);
    requireAllowedTodoSheet_(sheetName);
    const sheet = ss.getSheetByName(sheetName);
    if (!sheet || rowNum < 2 || rowNum > sheet.getLastRow()) {
      throw makeError_(404, "Baris To-Do tidak ditemukan.");
    }
    const nextStatus = normalizeTodoStatus_(d.status || "Done");
    const doneDateStr = nextStatus === "Done" ? d.tanggal_done || todayWib : "";
    sheet.getRange(rowNum, 4).setValue(nextStatus);
    sheet
      .getRange(rowNum, 5)
      .setValue(doneDateStr ? parseDateForSheet_(doneDateStr) : "");
    const title = String(sheet.getRange(rowNum, 3).getValue() || "");
    writeAudit_(
      session.username,
      "COMPLETE_TODO",
      sheetName,
      "R" + rowNum,
      title + " -> " + nextStatus,
    );
    return { ok: true, id: d.id };
  }

  if (!d.nama_aktifitas) throw makeError_(400, "Nama Aktifitas wajib diisi.");

  const targetSheetName = d.category || "To Do";
  requireAllowedTodoSheet_(targetSheetName);
  const targetSheet = getOrCreateTodoSheet_(ss, targetSheetName);

  const status = d.status || "In Progress";
  const tanggal = d.tanggal || todayWib;
  const tanggalDone = status === "Done" ? d.tanggal_done || todayWib : "";
  const tanggalCell = parseDateForSheet_(tanggal);
  const tanggalDoneCell = tanggalDone ? parseDateForSheet_(tanggalDone) : "";

  // Mode EDIT jika d.id ada (format: "Nama Sheet::RowNumber")
  if (d.id && String(d.id).includes("::")) {
    const parts = String(d.id).split("::");
    const oldSheetName = parts[0];
    const oldRowNum = Number(parts[1]);

    if (
      oldSheetName === targetSheetName &&
      oldRowNum >= 2 &&
      oldRowNum <= targetSheet.getLastRow()
    ) {
      const existingNo =
        targetSheet.getRange(oldRowNum, 1).getValue() || oldRowNum - 1;
      targetSheet
        .getRange(oldRowNum, 1, 1, 7)
        .setValues([
          [
            existingNo,
            tanggalCell,
            d.nama_aktifitas,
            status,
            tanggalDoneCell,
            d.pic || "",
            d.keterangan || "",
          ],
        ]);
      writeAudit_(
        session.username,
        "UPDATE_TODO",
        targetSheetName,
        "R" + oldRowNum,
        d.nama_aktifitas + " -> " + status,
      );
      return { ok: true, id: targetSheetName + "::" + oldRowNum };
    } else if (oldRowNum >= 2) {
      requireAllowedTodoSheet_(oldSheetName);
      const oldSheet = ss.getSheetByName(oldSheetName);
      if (oldSheet && oldRowNum <= oldSheet.getLastRow()) {
        oldSheet.deleteRow(oldRowNum);
      }
    }
  }

  // Mode TAMBAH BARU
  const nextRow = Math.max(2, targetSheet.getLastRow() + 1);
  const nextNo = nextRow - 1;
  targetSheet
    .getRange(nextRow, 1, 1, 7)
    .setValues([
      [
        nextNo,
        tanggalCell,
        d.nama_aktifitas,
        status,
        tanggalDoneCell,
        d.pic || session.nama_lengkap,
        d.keterangan || "",
      ],
    ]);

  writeAudit_(
    session.username,
    "CREATE_TODO",
    targetSheetName,
    "R" + nextRow,
    d.nama_aktifitas,
  );
  return { ok: true, id: targetSheetName + "::" + nextRow };
}

function handleDeleteToDo_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  if (!req.id || !String(req.id).includes("::")) {
    throw makeError_(400, "ID To-Do tidak valid.");
  }

  const parts = String(req.id).split("::");
  const sheetName = parts[0];
  const rowNum = Number(parts[1]);
  requireAllowedTodoSheet_(sheetName);
  const sheet = ss.getSheetByName(sheetName);

  if (!sheet || rowNum < 2 || rowNum > sheet.getLastRow()) {
    throw makeError_(404, "Baris To-Do tidak ditemukan.");
  }

  const title = sheet.getRange(rowNum, 3).getValue();
  sheet.deleteRow(rowNum);
  writeAudit_(
    session.username,
    "DELETE_TODO",
    sheetName,
    "R" + rowNum,
    String(title),
  );
  return { ok: true };
}

function requireAllowedTodoSheet_(sheetName) {
  if (CONFIG.TODO_CATEGORIES.indexOf(sheetName) === -1) {
    throw makeError_(400, "Kategori To-Do tidak valid: " + sheetName);
  }
}

function getOrCreateTodoSheet_(ss, sheetName) {
  requireAllowedTodoSheet_(sheetName);
  let sheet = ss.getSheetByName(sheetName);
  if (!sheet) {
    sheet = ss.insertSheet(sheetName);
    sheet
      .getRange(1, 1, 1, 7)
      .setValues([
        [
          "No",
          "Tanggal",
          "Nama Aktifitas",
          "Status",
          "Tanggal Done",
          "PIC",
          "Keterangan",
        ],
      ]);
  }
  return sheet;
}

function normalizeTodoStatus_(val) {
  const s = String(val || "")
    .trim()
    .toLowerCase();
  if (s.startsWith("done")) return "Done";
  if (s.startsWith("cancel")) return "Cancel";
  return "In Progress";
}

function extractTodoYear_(rawVal, formattedStr) {
  const str = String(formattedStr || "");
  if (/^\d{4}/.test(str)) {
    return str.slice(0, 4);
  }
  if (rawVal instanceof Date && !isNaN(rawVal.getTime())) {
    return formatDateOnly_(rawVal).slice(0, 4);
  }
  const m = String(rawVal || str).match(/\b(20\d{2})\b/);
  return m ? m[1] : "";
}

// ============================================================================
// MODUL 3: LIST MEETING
// ============================================================================

function handleGetMeetings_(req, optSs, optSheetMap) {
  const ss = optSs || SpreadsheetApp.getActiveSpreadsheet();
  const sheet = optSheetMap
    ? findSheetByNameFlexible_(ss, CONFIG.SHEET_MEETING, optSheetMap)
    : ss.getSheetByName(CONFIG.SHEET_MEETING);
  if (!sheet) return { ok: true, items: [] };

  const lastRow = sheet.getLastRow();
  if (lastRow < 3) return { ok: true, items: [] };

  const rows = sheet.getRange(3, 1, lastRow - 2, 7).getValues();
  const items = [];
  for (let i = 0; i < rows.length; i++) {
    const [no, tanggal, waktu, nama, hasil, pic, ket] = rows[i];
    if (!nama && !tanggal && !hasil) continue;
    items.push({
      rowNumber: i + 3,
      no: no || items.length + 1,
      tanggal: formatDateOnly_(tanggal),
      waktu: String(waktu || ""),
      nama_aktifitas: String(nama || ""),
      update_hasil: String(hasil || ""),
      pic: String(pic || ""),
      keterangan: String(ket || ""),
    });
  }
  return { ok: true, items: items.reverse() };
}

function handleSaveMeeting_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = ss.getSheetByName(CONFIG.SHEET_MEETING);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_MEETING);
    sheet
      .getRange(2, 1, 1, 7)
      .setValues([
        [
          "No",
          "Tanggal\n(mm-dd-yyyy)",
          "Waktu",
          "Nama Aktifitas",
          "Update Hasil",
          "PIC",
          "Keterangan",
        ],
      ]);
  }

  const d = req.data || {};
  if (!d.nama_aktifitas)
    throw makeError_(400, "Nama Aktifitas meeting wajib diisi.");

  if (d.rowNumber && Number(d.rowNumber) >= 3) {
    const rNum = Number(d.rowNumber);
    const existingNo = sheet.getRange(rNum, 1).getValue() || rNum - 2;
    sheet
      .getRange(rNum, 1, 1, 7)
      .setValues([
        [
          existingNo,
          parseDateForSheet_(d.tanggal || ""),
          d.waktu || "",
          d.nama_aktifitas,
          d.update_hasil || "",
          d.pic || "",
          d.keterangan || "",
        ],
      ]);
    writeAudit_(
      session.username,
      "UPDATE_MEETING",
      CONFIG.SHEET_MEETING,
      "R" + rNum,
      d.nama_aktifitas,
    );
    return { ok: true, rowNumber: rNum };
  }

  const nextRow = Math.max(3, sheet.getLastRow() + 1);
  const nextNo = nextRow - 2;
  sheet
    .getRange(nextRow, 1, 1, 7)
    .setValues([
      [
        nextNo,
        parseDateForSheet_(d.tanggal || formatWibDate_(new Date(), false)),
        d.waktu || "",
        d.nama_aktifitas,
        d.update_hasil || "",
        d.pic || session.nama_lengkap,
        d.keterangan || "",
      ],
    ]);
  writeAudit_(
    session.username,
    "CREATE_MEETING",
    CONFIG.SHEET_MEETING,
    "R" + nextRow,
    d.nama_aktifitas,
  );
  return { ok: true, rowNumber: nextRow };
}

function handleDeleteMeeting_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.SHEET_MEETING);
  const rNum = Number(req.rowNumber);
  if (!sheet || rNum < 3) throw makeError_(400, "Row number tidak valid.");
  const title = sheet.getRange(rNum, 4).getValue();
  sheet.deleteRow(rNum);
  writeAudit_(
    session.username,
    "DELETE_MEETING",
    CONFIG.SHEET_MEETING,
    "R" + rNum,
    String(title),
  );
  return { ok: true };
}

// ============================================================================
// MODUL 4: ACTIVITY & DEPLOYMENT LOG BULANAN (AUTO-ROUTING SHEET BULAN)
// ============================================================================

const DOWNTIME_KEYS = [
  "xpora",
  "gbonline",
  "cxo",
  "edc",
  "dashboard_bg",
  "bau",
];
const DEFAULT_DOWNTIME_COLS = {
  xpora: 9,
  gbonline: 10,
  cxo: 11,
  edc: 12,
  dashboard_bg: 13,
  bau: 14,
};

function mapDowntimeHeaderKey_(label) {
  const s = String(label || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");
  if (!s) return "";
  if (s === "xpora" || s.indexOf("xpora") !== -1) return "xpora";
  if (
    s === "gbonline" ||
    s === "gb" ||
    s === "gbo" ||
    s.indexOf("gbonline") !== -1
  )
    return "gbonline";
  if (s === "cxo" || s.indexOf("cxo") !== -1) return "cxo";
  if (s === "edc" || s.indexOf("edc") === 0) return "edc";
  if (
    s === "dashboardbg" ||
    s === "dashboardbpjs" ||
    s === "dashbg" ||
    s === "dashboard" ||
    s === "bg" ||
    s.indexOf("dashboardbg") !== -1
  ) {
    return "dashboard_bg";
  }
  if (s === "bau") return "bau";
  return "";
}

function getDowntimeLayout_(values) {
  const headerRow0 = values[0] || [];
  let matched = {};
  let subHeaderRowIdx = -1;
  let count = 0;

  for (let r = 1; r < Math.min(4, values.length); r++) {
    const row = values[r] || [];
    const colMap = {};
    let rowCount = 0;
    for (let c = 9; c < row.length; c++) {
      const key = mapDowntimeHeaderKey_(row[c]);
      if (key && colMap[key] === undefined) {
        colMap[key] = c;
        rowCount++;
      }
    }
    if (rowCount > 0) {
      matched = colMap;
      subHeaderRowIdx = r;
      count = rowCount;
      break;
    }
  }

  if (count === 0 && values.length > 0) {
    const colMap = {};
    let rowCount = 0;
    for (let c = 9; c < headerRow0.length; c++) {
      const key = mapDowntimeHeaderKey_(headerRow0[c]);
      if (key && colMap[key] === undefined) {
        colMap[key] = c;
        rowCount++;
      }
    }
    if (rowCount > 0) {
      matched = colMap;
      count = rowCount;
    }
  }

  const fullColMap = {};
  const usedCols = {};
  Object.keys(matched).forEach((k) => {
    fullColMap[k] = matched[k];
    usedCols[matched[k]] = true;
  });

  const baseOffset = matched.xpora !== undefined ? matched.xpora - 9 : 0;
  DOWNTIME_KEYS.forEach((key, idx) => {
    if (fullColMap[key] !== undefined) return;
    const candidateCol = Math.max(9, 9 + baseOffset + idx);
    const h0 = String(headerRow0[candidateCol] || "")
      .trim()
      .toLowerCase();
    const isUnrelatedColHeader =
      h0 && h0.indexOf("downtime") === -1 && !mapDowntimeHeaderKey_(h0);
    if (!usedCols[candidateCol] && !isUnrelatedColHeader) {
      fullColMap[key] = candidateCol;
      usedCols[candidateCol] = true;
    } else if (
      !usedCols[DEFAULT_DOWNTIME_COLS[key]] &&
      baseOffset === 0 &&
      !isUnrelatedColHeader
    ) {
      fullColMap[key] = DEFAULT_DOWNTIME_COLS[key];
      usedCols[DEFAULT_DOWNTIME_COLS[key]] = true;
    }
  });

  return {
    hasSubHeaders: count > 0,
    subHeaderRowIdx: subHeaderRowIdx,
    colMap: fullColMap,
  };
}

function isSummaryHeaderRow_(r) {
  const b = String(r[1] || "")
    .trim()
    .toLowerCase();
  const c = String(r[2] || "")
    .trim()
    .toLowerCase();
  return b === "promote" && c === "done";
}

function isSummaryOrErrorRow_(r) {
  const a = String(r[0] || "").trim();
  const b = String(r[1] || "").trim();
  const bLow = b.toLowerCase();
  if (
    b.indexOf("#") === 0 &&
    !String(r[3] || "").trim() &&
    !String(r[4] || "").trim()
  ) {
    return true;
  }
  const summaryLabels = ["cr", "mr", "ir", "aktifitas", "aktivitas", "total"];
  if (
    (!a || a.indexOf("#") === 0) &&
    summaryLabels.indexOf(bLow) !== -1 &&
    !String(r[3] || "").trim() &&
    !String(r[4] || "").trim()
  ) {
    return true;
  }
  return false;
}

function readActivitySheet_(sheet, sheetName) {
  if (!sheet) {
    return { ok: true, sheetName: sheetName, items: [], exists: false };
  }

  const lastRow = sheet.getLastRow();
  const lastCol = sheet.getLastColumn();
  if (lastRow < 2 || lastCol < 2) {
    return { ok: true, sheetName: sheetName, items: [], exists: true };
  }

  const numCols =
    lastCol >= 15 ? Math.min(25, lastCol) : Math.min(sheet.getMaxColumns(), 15);
  const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
  const layout = getDowntimeLayout_(values);
  const items = [];

  for (let i = 1; i < values.length; i++) {
    const r = values[i];
    if (isSummaryHeaderRow_(r)) break;
    if (
      i === layout.subHeaderRowIdx ||
      String(r[9] || "")
        .trim()
        .toLowerCase() === "xpora"
    )
      continue;
    if (isSummaryOrErrorRow_(r)) continue;
    if (!r[1] && !r[2] && !r[3] && !r[5]) continue;

    const m = layout.colMap;
    const dtXpora =
      m.xpora !== undefined && m.xpora < r.length ? parseNum_(r[m.xpora]) : 0;
    const dtGb =
      m.gbonline !== undefined && m.gbonline < r.length
        ? parseNum_(r[m.gbonline])
        : 0;
    const dtCxo =
      m.cxo !== undefined && m.cxo < r.length ? parseNum_(r[m.cxo]) : 0;
    const dtEdc =
      m.edc !== undefined && m.edc < r.length ? parseNum_(r[m.edc]) : 0;
    const dtDashBg =
      m.dashboard_bg !== undefined && m.dashboard_bg < r.length
        ? parseNum_(r[m.dashboard_bg])
        : 0;
    const dtBau =
      m.bau !== undefined && m.bau < r.length ? parseNum_(r[m.bau]) : 0;

    items.push({
      rowNumber: i + 1,
      sheetName: sheetName,
      no: r[0] || items.length + 1,
      tanggal: formatDateOnly_(r[1]),
      sistem: String(r[2] || ""),
      nama_aktifitas: String(r[3] || ""),
      no_cr_ir: String(r[4] || ""),
      diskripsi: String(r[5] || ""),
      uic: String(r[6] || ""),
      keterangan: String(r[7] || ""),
      status: String(r[8] || ""),
      downtime: {
        xpora: dtXpora,
        gbonline: dtGb,
        cxo: dtCxo,
        edc: dtEdc,
        dashboard_bg: dtDashBg,
        bau: dtBau,
      },
      downtime_total: dtXpora + dtGb + dtCxo + dtEdc + dtDashBg + dtBau,
    });
  }

  return { ok: true, sheetName: sheetName, items: items, exists: true };
}

function findInsertTargetRow_(sheet, values) {
  let summaryIdx = -1;
  for (let i = 1; i < values.length; i++) {
    if (isSummaryHeaderRow_(values[i])) {
      summaryIdx = i;
      if (i > 1 && isSummaryOrErrorRow_(values[i - 1])) {
        summaryIdx = i - 1;
      }
      break;
    }
  }

  if (summaryIdx === -1) {
    let lastFilled = 1;
    for (let i = values.length - 1; i >= 1; i--) {
      if (values[i].some((c) => String(c || "").trim() !== "")) {
        lastFilled = i + 1;
        break;
      }
    }
    return Math.max(2, lastFilled + 1);
  }

  let lastDataRow = 1;
  for (let i = summaryIdx - 1; i >= 1; i--) {
    const r = values[i];
    if (
      r[1] ||
      r[2] ||
      r[3] ||
      r[5] ||
      String(r[9] || "")
        .trim()
        .toLowerCase() === "xpora"
    ) {
      lastDataRow = i + 1;
      break;
    }
  }
  const candidateRow = Math.max(2, lastDataRow + 1);
  const summaryRowNum = summaryIdx + 1;
  if (candidateRow >= summaryRowNum) {
    sheet.insertRowBefore(summaryRowNum);
    return summaryRowNum;
  }
  return candidateRow;
}

function writeCellsPreservingFormulas_(sheet, rowNum, startCol, valuesArr) {
  const range = sheet.getRange(rowNum, startCol, 1, valuesArr.length);
  const formulas = range.getFormulas()[0];
  if (!formulas.some(Boolean)) {
    range.setValues([valuesArr]);
    return;
  }
  for (let i = 0; i < valuesArr.length; i++) {
    if (!formulas[i]) {
      sheet.getRange(rowNum, startCol + i).setValue(valuesArr[i]);
    }
  }
}

function writeActivityRow_(ss, targetSheetName, d, session, auditPrefix) {
  if (!d.tanggal || !d.sistem || !d.nama_aktifitas) {
    throw makeError_(400, "Tanggal, Sistem, dan Nama Aktifitas wajib diisi.");
  }
  requireAllowedActivitySheet_(targetSheetName);

  let sheet = findSheetByNameFlexible_(ss, targetSheetName);
  if (!sheet) {
    sheet = ss.insertSheet(targetSheetName);
  }
  if (sheet.getLastRow() === 0) {
    sheet
      .getRange(1, 1, 1, 10)
      .setValues([
        [
          "No",
          "Tanggal\n(mm-dd-yyyy)",
          "Sistem",
          "Nama Aktifitas",
          "No. CR/IR",
          "Diskripsi",
          "UIC",
          "Keterangan",
          "Status",
          "Downtime (second)",
        ],
      ]);
    sheet
      .getRange(2, 10, 1, 6)
      .setValues([["Xpora", "GB Online", "CXO", "EDC", "Dashboard BG", "BAU"]]);
  }

  const lastRow = sheet.getLastRow();
  const lastCol = Math.max(10, sheet.getLastColumn());
  let maxCols = lastCol < 15 ? sheet.getMaxColumns() : 0;
  const numCols = lastCol >= 15 ? Math.min(25, lastCol) : Math.min(maxCols, 15);

  const rNum = Number(d.rowNumber);
  const sameSheet =
    !d.sheetName ||
    String(d.sheetName).trim().toLowerCase() ===
      String(targetSheetName).trim().toLowerCase();
  const isEdit = rNum >= 2 && rNum <= lastRow && sameSheet;

  const rowsToRead = isEdit ? Math.min(4, lastRow) : lastRow;
  const values = sheet.getRange(1, 1, rowsToRead, numCols).getValues();
  const layout = getDowntimeLayout_(values);

  const dt = d.downtime || {};
  const dateForSheet = parseDateForSheet_(d.tanggal);
  const mainCols = [
    dateForSheet,
    d.sistem,
    d.nama_aktifitas,
    d.no_cr_ir || "",
    d.diskripsi || "",
    d.uic || session.nama_lengkap,
    d.keterangan || "",
    d.status || "Done",
  ];

  let targetRow = rNum;
  if (!isEdit) {
    targetRow = findInsertTargetRow_(sheet, values);
    const colAFormula =
      targetRow > 2 ? sheet.getRange(targetRow - 1, 1).getFormula() : "";
    if (colAFormula) {
      sheet.getRange(targetRow - 1, 1).copyTo(sheet.getRange(targetRow, 1));
    } else if (!sheet.getRange(targetRow, 1).getFormula()) {
      sheet.getRange(targetRow, 1).setValue(Math.max(1, targetRow - 2));
    }
  }

  writeCellsPreservingFormulas_(sheet, targetRow, 2, mainCols);

  const colEntries = [];
  Object.keys(layout.colMap).forEach((key) => {
    colEntries.push({ key: key, colNum: layout.colMap[key] + 1 });
  });
  if (colEntries.length > 0) {
    let minCol = colEntries[0].colNum;
    let maxCol = colEntries[0].colNum;
    colEntries.forEach((item) => {
      if (item.colNum < minCol) minCol = item.colNum;
      if (item.colNum > maxCol) maxCol = item.colNum;
    });
    if (maxCol > lastCol) {
      if (!maxCols) maxCols = sheet.getMaxColumns();
      if (maxCol > maxCols) {
        sheet.insertColumnsAfter(maxCols, maxCol - maxCols);
      }
    }
    const span = maxCol - minCol + 1;
    const dtRange = sheet.getRange(targetRow, minCol, 1, span);
    const dtFormulas = dtRange.getFormulas()[0];
    if (span === colEntries.length && !dtFormulas.some(Boolean)) {
      const dtValues = new Array(span);
      colEntries.forEach((item) => {
        dtValues[item.colNum - minCol] = Number(dt[item.key] || 0);
      });
      dtRange.setValues([dtValues]);
    } else {
      colEntries.forEach((item) => {
        if (!dtFormulas[item.colNum - minCol]) {
          sheet
            .getRange(targetRow, item.colNum)
            .setValue(Number(dt[item.key] || 0));
        }
      });
    }
  }

  writeAudit_(
    session.username,
    (isEdit ? "UPDATE_" : "CREATE_") + auditPrefix,
    targetSheetName,
    "R" + targetRow,
    d.sistem + " - " + (d.no_cr_ir || ""),
  );
  return { ok: true, sheetName: targetSheetName, rowNumber: targetRow };
}

function safeDeleteRow_(sheet, rNum) {
  sheet.deleteRow(rNum);
  if (rNum <= sheet.getLastRow()) {
    const formulaAfter = sheet.getRange(rNum, 1).getFormula();
    if (formulaAfter && formulaAfter.indexOf("#REF!") !== -1) {
      if (rNum > 3 && sheet.getRange(rNum - 1, 1).getFormula()) {
        sheet.getRange(rNum - 1, 1).copyTo(sheet.getRange(rNum, 1));
      } else {
        sheet.getRange(rNum, 1).setValue(Math.max(1, rNum - 2));
      }
    }
  }
}

function handleGetActivities_(req) {
  const year = String(req.year || new Date().getFullYear());
  const month = String(req.month || "Maret");
  const sheetName = month + " " + year;

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findActivityMonthSheet_(ss, month, year);
  return readActivitySheet_(sheet, sheet ? sheet.getName() : sheetName);
}

function handleGetActivitiesByYear_(req) {
  const year = String(req.year || new Date().getFullYear());
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const months = {};

  CONFIG.MONTH_NAMES.forEach((monthName) => {
    const targetName = monthName + " " + year;
    const sheet = findActivityMonthSheet_(ss, monthName, year, sheetMap);
    const res = readActivitySheet_(sheet, sheet ? sheet.getName() : targetName);
    months[monthName] = {
      sheetName: res.sheetName,
      exists: res.exists,
      items: res.items || [],
    };
  });

  return { ok: true, year: year, months: months };
}

function handleSaveActivity_(req, session) {
  const d = req.data || {};
  if (!d.tanggal || !d.sistem || !d.nama_aktifitas) {
    throw makeError_(400, "Tanggal, Sistem, dan Nama Aktifitas wajib diisi.");
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let targetSheetName = d.sheetName;
  if (!targetSheetName) {
    const m = String(d.tanggal)
      .trim()
      .match(/^(\d{4})-(\d{2})-(\d{2})$/);
    let yr = "";
    let moName = "";
    if (m) {
      yr = m[1];
      moName = CONFIG.MONTH_NAMES[Number(m[2]) - 1] || "Januari";
    } else {
      const dtObj = new Date(d.tanggal);
      yr = String(dtObj.getFullYear());
      moName = CONFIG.MONTH_NAMES[dtObj.getMonth()];
    }
    targetSheetName = moName + " " + yr;
    if (yr === "2023") {
      const existing2023 = findActivityMonthSheet_(ss, moName, yr);
      if (existing2023) targetSheetName = existing2023.getName();
    }
  } else {
    requireAllowedActivitySheet_(targetSheetName);
  }
  return writeActivityRow_(ss, targetSheetName, d, session, "ACTIVITY");
}

function handleDeleteActivity_(req, session) {
  requireAllowedActivitySheet_(req.sheetName);
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findSheetByNameFlexible_(ss, req.sheetName);
  const rNum = Number(req.rowNumber);
  if (!sheet || rNum < 2 || rNum > sheet.getLastRow())
    throw makeError_(400, "Target hapus tidak valid.");
  safeDeleteRow_(sheet, rNum);
  writeAudit_(
    session.username,
    "DELETE_ACTIVITY",
    req.sheetName,
    "R" + rNum,
    "Hapus baris aktivitas",
  );
  return { ok: true };
}

// ============================================================================
// MODUL 5: PROJECT, IR, MR, SR & SHEET TAHUNAN
// ============================================================================

function buildSheetMap_(ss) {
  const exact = Object.create(null);
  const clean = Object.create(null);
  const sheets = ss.getSheets();
  for (let i = 0; i < sheets.length; i++) {
    const s = sheets[i];
    const name = s.getName();
    exact[name] = s;
    const norm = name.trim().toLowerCase();
    if (!clean[norm]) clean[norm] = s;
  }
  return { exact: exact, clean: clean };
}

function findSheetByNameFlexible_(ss, targetName, sheetMap) {
  if (sheetMap) {
    const raw = String(targetName || "");
    return (
      sheetMap.exact[raw] || sheetMap.clean[raw.trim().toLowerCase()] || null
    );
  }
  const sheet = ss.getSheetByName(targetName);
  if (sheet) return sheet;
  const cleanTarget = String(targetName || "")
    .trim()
    .toLowerCase();
  const sheets = ss.getSheets();
  for (let i = 0; i < sheets.length; i++) {
    if (sheets[i].getName().trim().toLowerCase() === cleanTarget) {
      return sheets[i];
    }
  }
  return null;
}

function findActivityMonthSheet_(ss, monthName, yearStr, sheetMap) {
  let sheet = findSheetByNameFlexible_(ss, monthName + " " + yearStr, sheetMap);
  if (!sheet && String(yearStr) === "2023") {
    sheet = findSheetByNameFlexible_(ss, monthName, sheetMap);
  }
  return sheet;
}

function requireAllowedActivitySheet_(sheetName) {
  const norm = String(sheetName || "")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase();
  if (!norm) {
    throw makeError_(400, "Nama sheet Activity tidak boleh kosong.");
  }
  const parts = norm.split(" ");
  const monthIdx = CONFIG.MONTH_NAMES.map((m) => m.toLowerCase()).indexOf(
    parts[0],
  );
  const validMonthly =
    monthIdx !== -1 &&
    (parts.length === 1 || (parts.length === 2 && /^\d{4}$/.test(parts[1])));
  if (!validMonthly) {
    throw makeError_(
      403,
      "Akses ditolak. Sheet '" +
        sheetName +
        "' bukan sheet Activity bulanan atau bersifat Read-Only.",
    );
  }
}

function handleGetSheetRecords_(req) {
  const sheetName = String(req.sheetName || "").trim();
  if (CONFIG.ANNUAL_SHEETS.indexOf(sheetName) === -1) {
    throw makeError_(400, "Sheet tidak terdaftar: " + sheetName);
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findSheetByNameFlexible_(ss, sheetName);
  return readActivitySheet_(sheet, sheetName);
}

function handleGetAllAnnualSheets_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const sheets = {};
  CONFIG.ANNUAL_SHEETS.forEach((sheetName) => {
    const sheet = findSheetByNameFlexible_(ss, sheetName, sheetMap);
    const res = readActivitySheet_(sheet, sheetName);
    sheets[sheetName] = {
      exists: res.exists,
      items: res.items || [],
    };
  });
  return { ok: true, sheets: sheets };
}

// ============================================================================
// MODUL 6: LIST TICKET & SLA BNIDIRECT (WTI)
// ============================================================================

function computeTicketAgeDays_(startYmd, endYmd) {
  const m1 = String(startYmd || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
  const m2 = String(endYmd || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m1 || !m2) return null;
  const t1 = Date.UTC(Number(m1[1]), Number(m1[2]) - 1, Number(m1[3]));
  const t2 = Date.UTC(Number(m2[1]), Number(m2[2]) - 1, Number(m2[3]));
  return Math.max(0, Math.round((t2 - t1) / 86400000));
}

function normalizeTicketStatus_(val) {
  const s = String(val || "")
    .trim()
    .toLowerCase();
  if (s.startsWith("done") || s.startsWith("closed")) return "Done";
  return "In Progress";
}

function ticketSlaHeaderKeys_(headers) {
  return headers.map((header) =>
    normHeaderKey_(header).replace(/\([^)]*\)/g, "").replace(/[^a-z0-9]/g, ""),
  );
}

function formatTicketSlaDate_(value) {
  if (value instanceof Date) return formatDateOnly_(value);
  const text = String(value ?? "").trim();
  return /^\d{4}-\d{2}-\d{2}/.test(text) ? text.slice(0, 10) : text;
}

function readTicketsSheet_(sheet) {
  if (!sheet) return [];
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return [];
  const rows = sheet.getRange(1, 1, lastRow, sheet.getLastColumn()).getValues();
  const keys = ticketSlaHeaderKeys_(rows[0]);
  const index = (...names) => keys.findIndex((key) => names.includes(key));
  const col = {
    no: index("no", "nomor"),
    assign: index("tanggalassign", "tglassign", "assigndate", "tanggal"),
    closed: index("tanggalclosed", "tglclosed", "closeddate", "tanggaldone", "tgldone"),
    age: index("age", "agedays", "agehari", "umur", "umurhari"),
    ticket: index("noticket", "nomorticket", "notiket", "nomortiket", "ticketno", "ticketnumber", "ticketid"),
    nama: index("namaaktifitas", "namaaktivitas", "aktifitas", "aktivitas", "kegiatan", "deskripsi"),
    layanan: index("layanan", "aplikasi", "service", "sistem"),
    status: index("status"),
    pic: index("pic", "penanggungjawab"),
    ket: index("keterangan", "ket", "catatan", "remarks"),
  };
  // Pada layout lama kolom layanan berada di antara nama aktivitas dan status,
  // tetapi header-nya kosong.
  if (col.layanan < 0 && col.nama >= 0 && col.status === col.nama + 2 && !keys[col.nama + 1]) {
    col.layanan = col.nama + 1;
  }
  if (col.nama < 0 && col.ticket < 0) {
    console.warn("Header List Ticket tidak ditemukan di " + sheet.getName());
    return [];
  }
  const todayWib = formatWibDate_(new Date(), false);
  const items = [];

  for (let i = 1; i < rows.length; i++) {
    const r = rows[i];
    if (!r[col.assign] && !r[col.ticket] && !r[col.nama]) continue;

    const status = normalizeTicketStatus_(r[col.status]);
    const tanggalAssign = formatTicketSlaDate_(r[col.assign]);
    const tanggalClosed = formatTicketSlaDate_(r[col.closed]);
    const computedAge = computeTicketAgeDays_(
      tanggalAssign,
      status === "Done" ? tanggalClosed || todayWib : todayWib,
    );

    const ageValue = r[col.age];
    const parsedAge = String(ageValue ?? "").trim() ? Number(ageValue) : NaN;
    items.push({
      rowNumber: i + 1,
      no: r[col.no] || items.length + 1,
      no_ticket: String(r[col.ticket] ?? ""),
      tanggal_assign: tanggalAssign,
      tanggal_closed: tanggalClosed,
      age_days:
        computedAge !== null
          ? computedAge
          : Number.isFinite(parsedAge)
            ? Math.max(0, parsedAge)
            : null,
      nama_aktifitas: String(r[col.nama] ?? ""),
      layanan: String(r[col.layanan] ?? ""),
      status: status,
      pic: String(r[col.pic] ?? ""),
      keterangan: String(r[col.ket] ?? ""),
    });
  }
  return items;
}

function readSlaSheet_(sheet) {
  if (!sheet) return [];
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return [];
  const rows = sheet.getRange(1, 1, lastRow, sheet.getLastColumn()).getValues();
  const keys = ticketSlaHeaderKeys_(rows[0]);
  const col = todoColumns_(keys);
  const noCol = keys.findIndex((key) => key === "no" || key === "nomor");
  if (col.nama < 0) {
    console.warn("Header Nama Aktifitas tidak ditemukan di " + sheet.getName());
    return [];
  }
  const items = [];

  for (let i = 1; i < rows.length; i++) {
    const r = rows[i];
    if (!r[col.tanggal] && !r[col.nama]) continue;

    const status = normalizeTicketStatus_(r[col.status]);
    items.push({
      rowNumber: i + 1,
      no: r[noCol] || items.length + 1,
      tanggal: formatTicketSlaDate_(r[col.tanggal]),
      nama_aktifitas: String(r[col.nama] ?? ""),
      status: status,
      tanggal_done: formatTicketSlaDate_(r[col.done]),
      pic: String(r[col.pic] ?? ""),
      keterangan: String(r[col.ket] ?? ""),
    });
  }
  return items;
}

function handleGetTicketsAndSla_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  return {
    ok: true,
    tickets: readTicketsSheet_(
      findSheetByNameFlexible_(ss, CONFIG.SHEET_TICKET_READ, sheetMap),
    ),
    sla: readSlaSheet_(
      findSheetByNameFlexible_(ss, CONFIG.SHEET_SLA_READ, sheetMap),
    ),
  };
}

function getOrCreateSheetWithHeaders_(ss, sheetName, headers) {
  let sheet = findSheetByNameFlexible_(ss, sheetName);
  if (!sheet) {
    sheet = ss.insertSheet(sheetName);
    sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
  }
  return sheet;
}

function handleSaveTicket_(req, session) {
  const d = req.data || {};
  if (!d.nama_aktifitas)
    throw makeError_(400, "Nama Aktifitas tiket wajib diisi.");

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = getOrCreateSheetWithHeaders_(ss, CONFIG.SHEET_TICKET, [
    "Tanggal Assign\n(mm-dd-yyyy)",
    "Tanggal Closed\n(mm-dd-yyyy)",
    "Age",
    "No Ticket",
    "Nama Aktifitas",
    "",
    "Status",
    "PIC",
    "Keterangan",
  ]);
  const lastRow = sheet.getLastRow();
  const off =
    String(sheet.getRange(1, 1).getValue() || "")
      .trim()
      .toLowerCase() === "no"
      ? 1
      : 0;
  const rNum = Number(d.rowNumber);
  const isEdit = rNum >= 2 && rNum <= lastRow;
  const targetRow = isEdit ? rNum : Math.max(2, lastRow + 1);

  const status = normalizeTicketStatus_(d.status);
  const todayWib = formatWibDate_(new Date(), false);
  const tanggalAssign = d.tanggal_assign || todayWib;
  const tanggalClosed = status === "Done" ? d.tanggal_closed || todayWib : "";
  const ageDays = computeTicketAgeDays_(
    tanggalAssign,
    status === "Done" ? tanggalClosed : todayWib,
  );

  if (off === 1 && !isEdit && !sheet.getRange(targetRow, 1).getFormula()) {
    sheet.getRange(targetRow, 1).setValue(targetRow - 1);
  }
  const colsData = [
    parseDateForSheet_(tanggalAssign),
    tanggalClosed ? parseDateForSheet_(tanggalClosed) : "",
    ageDays !== null ? ageDays : "",
    d.no_ticket || "",
    d.nama_aktifitas,
    d.layanan || "",
    status,
    d.pic || session.nama_lengkap,
    d.keterangan || "",
  ];
  writeCellsPreservingFormulas_(sheet, targetRow, 1 + off, colsData);
  if (status === "Done") {
    sheet
      .getRange(targetRow, 2 + off)
      .setValue(parseDateForSheet_(tanggalClosed));
  }

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_TICKET" : "CREATE_TICKET",
    sheet.getName(),
    "R" + targetRow,
    (d.no_ticket || "Ticket") + " - " + d.nama_aktifitas,
  );
  return { ok: true, rowNumber: targetRow };
}

function handleSaveSla_(req, session) {
  const d = req.data || {};
  if (!d.nama_aktifitas)
    throw makeError_(400, "Nama Aktifitas SLA wajib diisi.");

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = getOrCreateSheetWithHeaders_(ss, CONFIG.SHEET_SLA, [
    "No",
    "Tanggal\n(mm-dd-yyyy)",
    "Nama Aktifitas",
    "Status",
    "Tanggal Done\n(mm-dd-yyyy)",
    "PIC",
    "Keterangan",
  ]);
  const lastRow = sheet.getLastRow();
  const rNum = Number(d.rowNumber);
  const isEdit = rNum >= 2 && rNum <= lastRow;
  const targetRow = isEdit ? rNum : Math.max(2, lastRow + 1);

  const status = normalizeTicketStatus_(d.status);
  const todayWib = formatWibDate_(new Date(), false);
  const tanggal = d.tanggal || todayWib;
  const tanggalDone = status === "Done" ? d.tanggal_done || todayWib : "";

  if (!isEdit && !sheet.getRange(targetRow, 1).getFormula()) {
    sheet.getRange(targetRow, 1).setValue(targetRow - 1);
  }
  const colsBG = [
    parseDateForSheet_(tanggal),
    d.nama_aktifitas,
    status,
    tanggalDone ? parseDateForSheet_(tanggalDone) : "",
    d.pic || session.nama_lengkap,
    d.keterangan || "",
  ];
  writeCellsPreservingFormulas_(sheet, targetRow, 2, colsBG);

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_SLA" : "CREATE_SLA",
    sheet.getName(),
    "R" + targetRow,
    d.nama_aktifitas + " -> " + status,
  );
  return { ok: true, rowNumber: targetRow };
}

function deleteFlatRow_(sheetName, rowNumber, session, auditAction) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findSheetByNameFlexible_(ss, sheetName);
  const rNum = Number(rowNumber);
  if (!sheet || rNum < 2 || rNum > sheet.getLastRow()) {
    throw makeError_(404, "Baris data tidak ditemukan.");
  }
  const rowVals = sheet
    .getRange(rNum, 1, 1, Math.max(5, sheet.getLastColumn()))
    .getValues()[0];
  const summary = String(rowVals[4] || rowVals[2] || rowVals[3] || "R" + rNum);
  safeDeleteRow_(sheet, rNum);
  writeAudit_(
    session.username,
    auditAction,
    sheet.getName(),
    "R" + rNum,
    summary,
  );
  return { ok: true };
}

function handleDeleteTicket_(req, session) {
  return deleteFlatRow_(
    CONFIG.SHEET_TICKET,
    req.rowNumber,
    session,
    "DELETE_TICKET",
  );
}

function handleDeleteSla_(req, session) {
  return deleteFlatRow_(CONFIG.SHEET_SLA, req.rowNumber, session, "DELETE_SLA");
}

// ============================================================================
// MODUL 7: SR IFM PIPELINE
// ============================================================================

const SR_IFM_DEFAULT_HEADERS = [
  "",
  "Request ID",
  "Change ID",
  "Rubrik Divisi Requestor",
  "Divisi",
  "Department",
  "Requester",
  "Layanan",
  "Detailed Description",
  "TaskName",
  "Status",
  "C_Asignee L",
  "Activate Time",
  "Grouping Aging",
  "Number of Task",
];

function formatDedupFlag_(val) {
  if (val === true || val === 1) return "TRUE";
  if (val === false || val === 0) return "FALSE";
  const s = String(val === null || val === undefined ? "" : val).trim();
  if (!s) return "";
  const up = s.toUpperCase();
  if (up === "TRUE" || up === "FALSE") return up;
  return s;
}

function detectSrIfmLayout_(values) {
  const maxScan = Math.min(15, values.length);
  for (let i = 0; i < maxScan; i++) {
    const row = values[i] || [];
    for (let c = 0; c <= 2; c++) {
      const cell = String(row[c] || "")
        .trim()
        .toLowerCase();
      if (cell === "request id" || cell === "req id") {
        return {
          headerIdx: i,
          dataStartIdx: i + 1,
          reqColIdx: c,
          hasDedupCol: c >= 1,
          startCol: c + 1,
        };
      }
    }
  }
  return {
    headerIdx: 0,
    dataStartIdx: 1,
    reqColIdx: 1,
    hasDedupCol: true,
    startCol: 2,
  };
}

function findSrIfmLastFilledRow_(values, layout) {
  let lastFilled = layout.dataStartIdx;
  const endIdx = Math.min(layout.reqColIdx + 13, 15);
  for (let i = values.length - 1; i >= layout.dataStartIdx; i--) {
    const r = values[i] || [];
    for (let c = layout.reqColIdx; c <= endIdx; c++) {
      if (String(r[c] || "").trim() !== "") {
        return i + 1;
      }
    }
  }
  return Math.max(layout.dataStartIdx, lastFilled);
}

function copySrIfmColAFormulaIfPresent_(sheet, firstTargetRow, rowCount) {
  if (firstTargetRow <= 2 || rowCount < 1) return;
  const prevFormula = sheet.getRange(firstTargetRow - 1, 1).getFormula();
  if (prevFormula) {
    sheet
      .getRange(firstTargetRow - 1, 1)
      .copyTo(sheet.getRange(firstTargetRow, 1, rowCount, 1));
  }
}

function readSrIfmSheet_(sheet, preserveOrder) {
  const emptyOpts = {
    rubrik: [],
    layanan: [],
    status: [],
    assignee: [],
    groupingAging: [],
  };
  if (!sheet) {
    return { ok: true, exists: false, items: [], options: emptyOpts };
  }
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) {
    return { ok: true, exists: true, items: [], options: emptyOpts };
  }
  const numCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(14, sheet.getLastColumn()),
  );
  const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
  const layout = detectSrIfmLayout_(values);
  const c0 = layout.reqColIdx;

  const items = [];
  const sets = {
    rubrik: Object.create(null),
    layanan: Object.create(null),
    status: Object.create(null),
    assignee: Object.create(null),
    groupingAging: Object.create(null),
  };

  for (let i = layout.dataStartIdx; i < values.length; i++) {
    const r = values[i];
    const reqId = String(r[c0] || "").trim();
    const chgId = String(r[c0 + 1] || "").trim();
    const taskName = String(r[c0 + 8] || "").trim();
    const desc = String(r[c0 + 7] || "");
    if (!reqId && !chgId && !taskName && !desc.trim()) continue;
    if (reqId.charAt(0) === "#" && !chgId && !taskName) continue;

    const rubrik = String(r[c0 + 2] || "").trim();
    const divisi = String(r[c0 + 3] || "").trim();
    const department = String(r[c0 + 4] || "").trim();
    const requester = String(r[c0 + 5] || "").trim();
    const layanan = String(r[c0 + 6] || "").trim();
    const status = String(r[c0 + 9] || "").trim();
    const assignee = String(r[c0 + 10] || "").trim();
    const activateRaw = r[c0 + 11];
    const activateTime =
      activateRaw instanceof Date
        ? formatDateCell_(activateRaw)
        : String(activateRaw || "").trim();
    const groupingAging = String(r[c0 + 12] || "").trim();
    const rawNumTask = r[c0 + 13];
    const numTask =
      rawNumTask === "" || rawNumTask === null || rawNumTask === undefined
        ? ""
        : parseNum_(rawNumTask);

    if (rubrik) sets.rubrik[rubrik] = true;
    if (layanan) sets.layanan[layanan] = true;
    if (status) sets.status[status] = true;
    if (assignee) sets.assignee[assignee] = true;
    if (groupingAging) sets.groupingAging[groupingAging] = true;

    items.push({
      rowNumber: i + 1,
      dedup_flag: layout.hasDedupCol ? formatDedupFlag_(r[0]) : "",
      request_id: reqId,
      change_id: chgId,
      rubrik_divisi: rubrik,
      divisi: divisi,
      department: department,
      requester: requester,
      layanan: layanan,
      detailed_description: desc,
      task_name: taskName,
      status: status,
      c_asignee_l: assignee,
      activate_time: activateTime,
      grouping_aging: groupingAging,
      number_of_task: numTask,
    });
  }

  if (!preserveOrder) items.reverse();
  const options = {
    rubrik: Object.keys(sets.rubrik).sort(),
    layanan: Object.keys(sets.layanan).sort(),
    status: Object.keys(sets.status).sort(),
    assignee: Object.keys(sets.assignee).sort(),
    groupingAging: Object.keys(sets.groupingAging).sort(),
  };

  return { ok: true, exists: true, items: items, options: options };
}

function readCountListSrSheet_(sheet) {
  if (!sheet) return [];
  const lastRow = sheet.getLastRow();
  const lastCol = sheet.getLastColumn();
  if (lastRow < 2 || lastCol < 4) return [];
  const values = sheet
    .getRange(
      1,
      1,
      lastRow,
      Math.min(sheet.getMaxColumns(), Math.max(8, lastCol)),
    )
    .getValues();
  let headerIdx = -1;
  let colMap = null;
  const maxScan = Math.min(10, values.length);
  for (let r = 0; r < maxScan; r++) {
    const row = values[r] || [];
    let picCol = -1;
    let closedCol = -1;
    let openCol = -1;
    let totalCol = -1;
    for (let c = 0; c < row.length; c++) {
      const h = String(row[c] || "")
        .trim()
        .toLowerCase();
      if (h === "nama" || h === "pic" || h === "c_asignee l") picCol = c;
      else if (h === "closed") closedCol = c;
      else if (h === "open") openCol = c;
      else if (h === "total") totalCol = c;
    }
    if (picCol !== -1 && (closedCol !== -1 || openCol !== -1)) {
      headerIdx = r;
      colMap = { picCol, closedCol, openCol, totalCol };
      break;
    }
  }
  if (headerIdx === -1 || !colMap) return [];

  const rows = [];
  for (let r = headerIdx + 1; r < values.length; r++) {
    const row = values[r] || [];
    const pic = String(row[colMap.picCol] || "").trim();
    if (
      !pic ||
      pic.charAt(0) === "#" ||
      pic.toLowerCase() === "total" ||
      pic.toLowerCase() === "grand total"
    ) {
      continue;
    }
    const closed =
      colMap.closedCol !== -1 ? parseNum_(row[colMap.closedCol]) : 0;
    const open = colMap.openCol !== -1 ? parseNum_(row[colMap.openCol]) : 0;
    const total =
      colMap.totalCol !== -1 ? parseNum_(row[colMap.totalCol]) : closed + open;
    rows.push({ pic: pic, closed: closed, open: open, total: total });
  }
  return rows;
}

function getSrIfmTargetSheetName_(req) {
  const t = String((req && req.sheetType) || "data").toLowerCase();
  if (
    ["assigned", "closed", "non_prod", "testing_non_prod", "prod"].indexOf(
      t,
    ) !== -1
  ) {
    throw makeError_(
      403,
      "Sheet ini bersifat Read-Only karena dikelola rumus otomatis di Google Sheets.",
    );
  }
  return t === "raw" ? CONFIG.SHEET_SR_RAW : CONFIG.SHEET_SR_IFM;
}

function getOrCreateSrIfmSheet_(ss, sheetName) {
  const target = sheetName || CONFIG.SHEET_SR_IFM;
  let sheet = findSheetByNameFlexible_(ss, target);
  if (!sheet) {
    sheet = ss.insertSheet(target);
    sheet.appendRow(
      target === CONFIG.SHEET_SR_RAW
        ? SR_IFM_DEFAULT_HEADERS.slice(1)
        : SR_IFM_DEFAULT_HEADERS,
    );
  }
  return sheet;
}

function buildSrIfmRowArray_(d) {
  const numTask =
    d.number_of_task === "" ||
    d.number_of_task === null ||
    d.number_of_task === undefined
      ? ""
      : parseNum_(d.number_of_task);
  return [
    String(d.request_id || "").trim(),
    String(d.change_id || "").trim(),
    String(d.rubrik_divisi || "").trim(),
    String(d.divisi || "").trim(),
    String(d.department || "").trim(),
    String(d.requester || "").trim(),
    String(d.layanan || "").trim(),
    String(d.detailed_description || ""),
    String(d.task_name || "").trim(),
    String(d.status || "").trim(),
    String(d.c_asignee_l || "").trim(),
    String(d.activate_time || "").trim(),
    String(d.grouping_aging || "").trim(),
    numTask,
  ];
}

function handleGetSrIfm_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const dataSheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_SR_IFM, sheetMap);
  const rawSheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_SR_RAW, sheetMap);
  const assignedSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_SR_ASSIGNED,
    sheetMap,
  );
  const closedSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_SR_CLOSED,
    sheetMap,
  );
  const countSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_SR_COUNT,
    sheetMap,
  );

  const dataRes = readSrIfmSheet_(dataSheet, false);
  const rawRes = readSrIfmSheet_(rawSheet, false);
  const assignedRes = readSrIfmSheet_(assignedSheet, true);
  const closedRes = readSrIfmSheet_(closedSheet, true);
  const countSheetRows = readCountListSrSheet_(countSheet);

  const stageDefs = {
    non_prod: CONFIG.SHEET_SR_NON_PROD,
    testing_non_prod: CONFIG.SHEET_SR_TEST_NON_PROD,
    prod: CONFIG.SHEET_SR_PROD,
  };
  const stageSheets = {};
  Object.keys(stageDefs).forEach(function (key) {
    const sh = findSheetByNameFlexible_(ss, stageDefs[key], sheetMap);
    const parsed = readSrIfmSheet_(sh, true);
    stageSheets[key] = {
      exists: parsed.exists,
      items: parsed.items,
      options: parsed.options,
    };
  });

  return {
    ok: true,
    exists: dataRes.exists,
    rawExists: rawRes.exists,
    assignedExists: assignedRes.exists,
    closedExists: closedRes.exists,
    items: dataRes.items,
    rawItems: rawRes.items,
    assignedItems: assignedRes.items,
    closedItems: closedRes.items,
    options: dataRes.options,
    rawOptions: rawRes.options,
    assignedOptions: assignedRes.options,
    closedOptions: closedRes.options,
    stageSheets: stageSheets,
    countSheetRows: countSheetRows,
  };
}

function handleSaveSrIfm_(req, session) {
  const targetName = getSrIfmTargetSheetName_(req);
  const d = req.data || {};
  const reqId = String(d.request_id || "").trim();
  const chgId = String(d.change_id || "").trim();
  const taskName = String(d.task_name || "").trim();
  if (!reqId && !chgId && !taskName) {
    throw makeError_(400, "Minimal isi Request ID, Change ID, atau TaskName.");
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = getOrCreateSrIfmSheet_(ss, targetName);
  const lastRow = sheet.getLastRow();
  const readCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(14, sheet.getLastColumn()),
  );
  const values =
    lastRow >= 1 ? sheet.getRange(1, 1, lastRow, readCols).getValues() : [];
  const layout = detectSrIfmLayout_(values);

  const rNum = Number(d.rowNumber);
  const isEdit = rNum > layout.dataStartIdx && rNum <= lastRow;
  const targetRow = isEdit ? rNum : findSrIfmLastFilledRow_(values, layout) + 1;
  const neededCols = layout.startCol + 13;
  const maxCols = sheet.getMaxColumns();
  if (neededCols > maxCols) {
    sheet.insertColumnsAfter(maxCols, neededCols - maxCols);
  }

  writeCellsPreservingFormulas_(
    sheet,
    targetRow,
    layout.startCol,
    buildSrIfmRowArray_(d),
  );
  if (!isEdit && layout.hasDedupCol) {
    copySrIfmColAFormulaIfPresent_(sheet, targetRow, 1);
  }

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_SR_IFM" : "CREATE_SR_IFM",
    sheet.getName(),
    "R" + targetRow,
    (chgId || reqId || taskName) + (d.status ? " -> " + d.status : ""),
  );
  return { ok: true, rowNumber: targetRow, sheetName: sheet.getName() };
}

function handleDeleteSrIfm_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const targetName = getSrIfmTargetSheetName_(req);
  const sheet = findSheetByNameFlexible_(ss, targetName);
  const rNum = Number(req.rowNumber);
  const lastRow = sheet ? sheet.getLastRow() : 0;
  if (!sheet || rNum < 2 || rNum > lastRow) {
    throw makeError_(404, "Baris SR IFM tidak ditemukan.");
  }
  const readCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(14, sheet.getLastColumn()),
  );
  const values = sheet
    .getRange(1, 1, Math.min(lastRow, 16), readCols)
    .getValues();
  const layout = detectSrIfmLayout_(values);
  if (rNum <= layout.dataStartIdx) {
    throw makeError_(400, "Baris header tidak dapat dihapus.");
  }
  const rowVals = sheet.getRange(rNum, 1, 1, readCols).getValues()[0];
  const summary = String(
    rowVals[layout.reqColIdx + 1] || rowVals[layout.reqColIdx] || "R" + rNum,
  );
  safeDeleteRow_(sheet, rNum);
  writeAudit_(
    session.username,
    "DELETE_SR_IFM",
    sheet.getName(),
    "R" + rNum,
    summary,
  );
  return { ok: true };
}

// ============================================================================
// MODUL 8: REFERENSI SR MR & BA DEPLOYMENT
// ============================================================================

const REF_SR_SEED_OPTIONS = {
  jenisSr: ["Deployment", "Non-Deployment"],
  pic: [],
  statusDok: ["Full Signed", "In Progress", "Rejected"],
  statusSr: ["Not Yet", "Ongoing", "Done"],
};

function formatRefDateCell_(val) {
  if (!val) return "";
  if (val instanceof Date) return formatDateOnly_(val);
  return String(val).trim();
}

function detectReferensiLayout_(values) {
  let headerIdx = -1;
  const maxRow = Math.min(values.length - 1, 150);
  for (let r = maxRow; r >= 0; r--) {
    const lower = (values[r] || []).map((c) =>
      String(c || "")
        .trim()
        .toLowerCase(),
    );
    if (
      lower.indexOf("tanggal sr") !== -1 ||
      (lower.indexOf("nama aktifitas") !== -1 &&
        lower.indexOf("jenis sr") !== -1)
    ) {
      headerIdx = r;
      break;
    }
  }
  if (headerIdx === -1) {
    for (let r = 0; r <= maxRow; r++) {
      const lower = (values[r] || []).map((c) =>
        String(c || "")
          .trim()
          .toLowerCase(),
      );
      if (
        lower.indexOf("nama aktifitas") !== -1 ||
        lower.indexOf("nama  request") !== -1 ||
        lower.indexOf("nama request") !== -1
      ) {
        headerIdx = r;
        break;
      }
    }
  }
  if (headerIdx === -1) headerIdx = 0;

  const hRow = (values[headerIdx] || []).map((c) =>
    String(c || "")
      .trim()
      .toLowerCase(),
  );
  const findCol = (names, fromIdx) => {
    const start = fromIdx || 0;
    for (let c = start; c < hRow.length; c++) {
      if (names.indexOf(hRow[c]) !== -1) return c;
    }
    return -1;
  };

  const noCol = findCol(["no"]);
  const tanggalCol = findCol([
    "tanggal sr",
    "tanggal",
    "tanggal\n(mm-dd-yyyy)",
  ]);
  const linkCol = findCol(["link dok"]);
  const aktifitasCol = findCol([
    "nama aktifitas",
    "nama  request",
    "nama request",
  ]);
  const corpCol = findCol(["corp"]);
  const jenisCol = findCol(["jenis sr"]);
  const assesmentCol = findCol(["dok assesment awal", "dok assessment awal"]);
  const picCol = findCol(["pic"]);
  const statusDokCol = findCol(["status dok", "status"]);
  const statusSrCol = findCol(["status sr"]);
  const ketDokCol = findCol(
    ["keterangan"],
    statusDokCol !== -1 ? statusDokCol + 1 : 10,
  );
  const ketSrCol = findCol(
    ["keterangan"],
    statusSrCol !== -1 ? statusSrCol + 1 : 12,
  );

  return {
    headerIdx: headerIdx,
    dataStartIdx: headerIdx + 1,
    cols: {
      no: noCol !== -1 ? noCol : 0,
      tanggal: tanggalCol !== -1 ? tanggalCol : 1,
      link: linkCol !== -1 ? linkCol : 2,
      aktifitas: aktifitasCol !== -1 ? aktifitasCol : 3,
      corp: corpCol !== -1 ? corpCol : 5,
      jenis: jenisCol !== -1 ? jenisCol : 6,
      assesment: assesmentCol !== -1 ? assesmentCol : 7,
      pic: picCol !== -1 ? picCol : 8,
      statusDok: statusDokCol !== -1 ? statusDokCol : 9,
      ketDok:
        ketDokCol !== -1 && ketDokCol !== ketSrCol
          ? ketDokCol
          : ketDokCol !== -1 && statusSrCol !== -1 && ketDokCol < statusSrCol
            ? ketDokCol
            : 11,
      statusSr: statusSrCol !== -1 ? statusSrCol : 12,
      ketSr: ketSrCol !== -1 ? ketSrCol : 13,
    },
  };
}

function extractLinkUrlFromCell_(rt, formula) {
  if (rt && typeof rt.getLinkUrl === "function") {
    const direct = rt.getLinkUrl();
    if (direct) return direct;
    if (typeof rt.getRuns === "function") {
      const runs = rt.getRuns();
      for (let i = 0; i < runs.length; i++) {
        const u = runs[i].getLinkUrl && runs[i].getLinkUrl();
        if (u) return u;
      }
    }
  }
  const f = String(formula || "");
  const m = f.match(/^=HYPERLINK\(\s*"([^"]+)"/i);
  return m ? m[1] : "";
}

function mergeSortedUnique_(baseArr, setMap) {
  const merged = Object.create(null);
  (baseArr || []).forEach((v) => {
    const s = String(v || "").trim();
    if (s) merged[s] = true;
  });
  Object.keys(setMap || {}).forEach((k) => {
    const s = String(k || "").trim();
    if (s) merged[s] = true;
  });
  return Object.keys(merged).sort();
}

function readReferensiSrSheet_(sheet) {
  const emptyOpts = {
    jenisSr: REF_SR_SEED_OPTIONS.jenisSr.slice(),
    pic: REF_SR_SEED_OPTIONS.pic.slice(),
    statusDok: REF_SR_SEED_OPTIONS.statusDok.slice(),
    statusSr: REF_SR_SEED_OPTIONS.statusSr.slice(),
  };
  if (!sheet) return { exists: false, items: [], options: emptyOpts };
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return { exists: true, items: [], options: emptyOpts };

  const numCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(14, sheet.getLastColumn()),
  );
  const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
  const layout = detectReferensiLayout_(values);
  const cols = layout.cols;

  let richLinks = null;
  let linkFormulas = null;
  const countRows = Math.max(0, lastRow - layout.dataStartIdx);
  if (countRows > 0 && cols.link < numCols) {
    const linkRange = sheet.getRange(
      layout.dataStartIdx + 1,
      cols.link + 1,
      countRows,
      1,
    );
    if (typeof linkRange.getRichTextValues === "function") {
      richLinks = linkRange.getRichTextValues();
    }
    if (typeof linkRange.getFormulas === "function") {
      linkFormulas = linkRange.getFormulas();
    }
  }

  const sets = {
    jenisSr: Object.create(null),
    pic: Object.create(null),
    statusDok: Object.create(null),
    statusSr: Object.create(null),
  };
  const items = [];

  for (let i = layout.dataStartIdx; i < values.length; i++) {
    const r = values[i];
    const tanggal = formatRefDateCell_(r[cols.tanggal]);
    const linkDok = String(r[cols.link] || "").trim();
    const namaAktifitas = String(r[cols.aktifitas] || "").trim();
    const corp = String(r[cols.corp] || "").trim();
    if (!tanggal && !linkDok && !namaAktifitas && !corp) continue;

    const relIdx = i - layout.dataStartIdx;
    const rt = richLinks && richLinks[relIdx] ? richLinks[relIdx][0] : null;
    const lf =
      linkFormulas && linkFormulas[relIdx] ? linkFormulas[relIdx][0] : "";
    const linkUrl = extractLinkUrlFromCell_(rt, lf);

    const jenisSr = String(r[cols.jenis] || "").trim();
    const pic = String(r[cols.pic] || "").trim();
    const statusDok = String(r[cols.statusDok] || "").trim();
    const statusSr = String(r[cols.statusSr] || "").trim();

    if (jenisSr) sets.jenisSr[jenisSr] = true;
    if (pic && pic !== "?") sets.pic[pic] = true;
    if (statusDok) sets.statusDok[statusDok] = true;
    if (statusSr) sets.statusSr[statusSr] = true;

    items.push({
      rowNumber: i + 1,
      no:
        r[cols.no] === "" || r[cols.no] === undefined
          ? items.length + 1
          : r[cols.no],
      tanggal_sr: tanggal,
      link_dok: linkDok,
      link_url: linkUrl,
      nama_aktifitas: namaAktifitas,
      corp: corp,
      jenis_sr: jenisSr,
      dok_assesment_awal: String(r[cols.assesment] || ""),
      pic: pic,
      status_dok: statusDok,
      ket_dok: String(r[cols.ketDok] || "").trim(),
      status_sr: statusSr,
      ket_sr: String(r[cols.ketSr] || "").trim(),
    });
  }

  return {
    exists: true,
    items: items,
    options: {
      jenisSr: mergeSortedUnique_(REF_SR_SEED_OPTIONS.jenisSr, sets.jenisSr),
      pic: mergeSortedUnique_(REF_SR_SEED_OPTIONS.pic, sets.pic),
      statusDok: mergeSortedUnique_(
        REF_SR_SEED_OPTIONS.statusDok,
        sets.statusDok,
      ),
      statusSr: mergeSortedUnique_(REF_SR_SEED_OPTIONS.statusSr, sets.statusSr),
    },
  };
}

function readBaDeploymentSheet_(sheet) {
  const emptyOpts = { sistem: [], pic: [], status: [] };
  if (!sheet) return { exists: false, items: [], options: emptyOpts };
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return { exists: true, items: [], options: emptyOpts };

  const numCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(7, sheet.getLastColumn()),
  );
  const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
  const sets = {
    sistem: Object.create(null),
    pic: Object.create(null),
    status: Object.create(null),
  };
  const items = [];

  for (let i = 1; i < values.length; i++) {
    const r = values[i];
    const prodDate = formatRefDateCell_(r[1]);
    const sistem = String(r[2] || "").trim();
    const crNo = String(r[3] || "").trim();
    const desc = String(r[4] || "").trim();
    if (!prodDate && !sistem && !crNo && !desc) continue;

    const pic = String(r[5] || "").trim();
    const status = String(r[6] || "").trim();

    if (sistem) sets.sistem[sistem] = true;
    if (pic) sets.pic[pic] = true;
    if (status) sets.status[status] = true;

    items.push({
      rowNumber: i + 1,
      no: r[0] === "" || r[0] === undefined ? items.length + 1 : r[0],
      prod_date: prodDate,
      sistem: sistem,
      cr_ir_mr_no: crNo,
      description: desc,
      pic: pic,
      status: status,
    });
  }

  items.reverse();
  return {
    exists: true,
    items: items,
    options: {
      sistem: Object.keys(sets.sistem).sort(),
      pic: Object.keys(sets.pic).sort(),
      status: Object.keys(sets.status).sort(),
    },
  };
}

function handleGetReferensiAndBa_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const refSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_REF_SR_MR,
    sheetMap,
  );
  const baSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_BA_DEPLOY,
    sheetMap,
  );

  const refRes = readReferensiSrSheet_(refSheet);
  const baRes = readBaDeploymentSheet_(baSheet);

  return {
    ok: true,
    refExists: refRes.exists,
    baExists: baRes.exists,
    referensi: refRes.items,
    refOptions: refRes.options,
    baItems: baRes.items,
    baOptions: baRes.options,
  };
}

function findLastFilledRowByCols_(values, startIdx, colIndices) {
  for (let i = values.length - 1; i >= startIdx; i--) {
    const r = values[i] || [];
    for (let k = 0; k < colIndices.length; k++) {
      if (String(r[colIndices[k]] || "").trim() !== "") return i + 1;
    }
  }
  return startIdx;
}

function writeCellPreservingFormula_(sheet, rowNum, colNum1Based, value) {
  const cell = sheet.getRange(rowNum, colNum1Based);
  if (!cell.getFormula()) {
    cell.setValue(value);
  }
}

function writeReferensiLinkCell_(sheet, rowNum, colNum1Based, label, url) {
  const cleanUrl = String(url || "").trim();
  const text = String(label || "").trim() || cleanUrl;
  const cell = sheet.getRange(rowNum, colNum1Based);
  if (cell.getFormula() && !cleanUrl) return;
  if (
    /^https?:\/\//i.test(cleanUrl) &&
    typeof SpreadsheetApp.newRichTextValue === "function"
  ) {
    const rtv = SpreadsheetApp.newRichTextValue()
      .setText(text)
      .setLinkUrl(cleanUrl)
      .build();
    cell.setRichTextValue(rtv);
  } else {
    cell.setValue(text);
  }
}

function handleSaveReferensiSr_(req, session) {
  const d = req.data || {};
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_REF_SR_MR);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_REF_SR_MR);
    sheet.appendRow([
      "No",
      "Tanggal SR",
      "Link Dok",
      "Nama Aktifitas",
      "",
      "Corp",
      "Jenis SR",
      "Dok Assesment Awal",
      "PIC",
      "Status Dok",
      "",
      "Keterangan",
      "Status SR",
      "Keterangan",
    ]);
  }

  const lastRow = sheet.getLastRow();
  const readCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(14, sheet.getLastColumn()),
  );
  const values =
    lastRow >= 1 ? sheet.getRange(1, 1, lastRow, readCols).getValues() : [];
  const layout = detectReferensiLayout_(values);
  const cols = layout.cols;

  const rNum = Number(d.rowNumber || req.rowNumber);
  const isEdit = rNum > layout.dataStartIdx && rNum <= lastRow;

  if (
    isEdit &&
    (req.inlineField === "status_dok" || req.inlineField === "status_sr")
  ) {
    const colIdx0 =
      req.inlineField === "status_dok" ? cols.statusDok : cols.statusSr;
    const nextVal = String(req.value || d[req.inlineField] || "").trim();
    writeCellPreservingFormula_(sheet, rNum, colIdx0 + 1, nextVal);
    writeAudit_(
      session.username,
      "QUICK_UPDATE_REF_SR",
      sheet.getName(),
      "R" + rNum,
      req.inlineField + " -> " + nextVal,
    );
    return { ok: true, rowNumber: rNum };
  }

  if (
    !String(d.nama_aktifitas || "").trim() &&
    !String(d.link_dok || "").trim()
  ) {
    throw makeError_(400, "Minimal isi Nama Aktifitas atau Link Dok.");
  }

  const targetRow = isEdit
    ? rNum
    : findLastFilledRowByCols_(values, layout.dataStartIdx, [
        cols.tanggal,
        cols.link,
        cols.aktifitas,
        cols.corp,
      ]) + 1;

  if (!isEdit) {
    const prevRowNo =
      targetRow > layout.dataStartIdx + 1
        ? Number(values[targetRow - 2]?.[cols.no] || 0)
        : 0;
    const seqNo =
      prevRowNo > 0
        ? prevRowNo + 1
        : Math.max(1, targetRow - layout.dataStartIdx);
    writeCellPreservingFormula_(sheet, targetRow, cols.no + 1, seqNo);
  }

  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.tanggal + 1,
    parseDateForSheet_(d.tanggal_sr || ""),
  );
  writeReferensiLinkCell_(
    sheet,
    targetRow,
    cols.link + 1,
    d.link_dok,
    d.link_url,
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.aktifitas + 1,
    String(d.nama_aktifitas || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.corp + 1,
    String(d.corp || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.jenis + 1,
    String(d.jenis_sr || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.assesment + 1,
    String(d.dok_assesment_awal || ""),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.pic + 1,
    String(d.pic || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.statusDok + 1,
    String(d.status_dok || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.ketDok + 1,
    String(d.ket_dok || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.statusSr + 1,
    String(d.status_sr || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.ketSr + 1,
    String(d.ket_sr || "").trim(),
  );

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_REF_SR" : "CREATE_REF_SR",
    sheet.getName(),
    "R" + targetRow,
    String(d.nama_aktifitas || d.link_dok || "").slice(0, 80),
  );
  return { ok: true, rowNumber: targetRow };
}

function handleDeleteReferensiSr_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_REF_SR_MR);
  const rNum = Number(req.rowNumber);
  const lastRow = sheet ? sheet.getLastRow() : 0;
  if (!sheet || rNum < 2 || rNum > lastRow) {
    throw makeError_(404, "Baris Referensi SR MR tidak ditemukan.");
  }
  const readCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(14, sheet.getLastColumn()),
  );
  const values = sheet
    .getRange(1, 1, Math.min(lastRow, 150), readCols)
    .getValues();
  const layout = detectReferensiLayout_(values);
  if (rNum <= layout.dataStartIdx) {
    throw makeError_(400, "Baris header tidak dapat dihapus.");
  }
  const rowVals = sheet.getRange(rNum, 1, 1, readCols).getValues()[0];
  const summary = String(
    rowVals[layout.cols.aktifitas] || rowVals[layout.cols.link] || "R" + rNum,
  );
  safeDeleteRow_(sheet, rNum);
  writeAudit_(
    session.username,
    "DELETE_REF_SR",
    sheet.getName(),
    "R" + rNum,
    summary,
  );
  return { ok: true };
}

function handleSaveBaDeployment_(req, session) {
  const d = req.data || {};
  if (
    !String(d.sistem || "").trim() &&
    !String(d.cr_ir_mr_no || "").trim() &&
    !String(d.description || "").trim()
  ) {
    throw makeError_(
      400,
      "Minimal isi Sistem, CR/IR/MR No., atau Description.",
    );
  }
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_BA_DEPLOY);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_BA_DEPLOY);
    sheet.appendRow([
      "No",
      "Prod Date",
      "Sistem",
      "CR/IR/MR No.",
      "Description",
      "PIC",
      "Status",
    ]);
  }

  const lastRow = sheet.getLastRow();
  const rNum = Number(d.rowNumber);
  const isEdit = rNum >= 2 && rNum <= lastRow;
  let targetRow = rNum;
  if (!isEdit) {
    const colVals =
      lastRow >= 1 ? sheet.getRange(1, 1, lastRow, 6).getValues() : [];
    targetRow = findLastFilledRowByCols_(colVals, 1, [1, 2, 3, 4]) + 1;
    if (sheet.getMaxColumns() < 7) {
      sheet.insertColumnsAfter(
        sheet.getMaxColumns(),
        7 - sheet.getMaxColumns(),
      );
    }
    const prevNo =
      targetRow > 2
        ? Number(sheet.getRange(targetRow - 1, 1).getValue() || 0)
        : 0;
    writeCellPreservingFormula_(
      sheet,
      targetRow,
      1,
      prevNo > 0 ? prevNo + 1 : Math.max(1, targetRow - 1),
    );
  }

  writeCellsPreservingFormulas_(sheet, targetRow, 2, [
    parseDateForSheet_(d.prod_date || ""),
    String(d.sistem || "").trim(),
    String(d.cr_ir_mr_no || "").trim(),
    String(d.description || "").trim(),
    String(d.pic || "").trim(),
    String(d.status || "").trim(),
  ]);

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_BA_DEPLOY" : "CREATE_BA_DEPLOY",
    sheet.getName(),
    "R" + targetRow,
    String(d.cr_ir_mr_no || d.sistem || "").slice(0, 80),
  );
  return { ok: true, rowNumber: targetRow };
}

function handleDeleteBaDeployment_(req, session) {
  return deleteFlatRow_(
    CONFIG.SHEET_BA_DEPLOY,
    req.rowNumber,
    session,
    "DELETE_BA_DEPLOY",
  );
}

// ============================================================================
// MODUL 9: MAXIMIZE UPTIME ("Uptime Terstruktur" & "catatan uptime")
// ============================================================================

const UPTIME_DEFAULT_HEADERS = [
  "Tanggal",
  "Kategori",
  "Sub Kategori",
  "No",
  "Aplikasi",
  "Nama Aktifitas Maximaze Uptime",
  "PIC",
  "Target",
  "Plan",
  "Existing",
  "Keterangan",
  "W2 Maret",
  "W3 Maret",
  "W4 Maret",
  "progress 7 April",
];

const CATATAN_UPTIME_DEFAULT_HEADERS = [
  "Tanggal",
  "Nama Catatan",
  "Link",
  "Isi Catatan",
];

function normHeaderKey_(val) {
  return String(val || "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ");
}

function detectUptimeLayout_(values, usePositionDefaults = true) {
  const normalize = (value) =>
    normHeaderKey_(value).replace(/\([^)]*\)/g, "").replace(/[^a-z0-9]/g, "");
  let headerIdx = -1;
  const maxScan = Math.min(values.length - 1, 10);
  for (let r = 0; r <= maxScan; r++) {
    const low = (values[r] || []).map(normalize);
    if (
      (low.includes("kategori") || low.includes("category")) &&
      ["subkategori", "aplikasi", "sistem", "app"].some((key) => low.includes(key))
    ) {
      headerIdx = r;
      break;
    }
  }
  if (headerIdx === -1) headerIdx = 0;
  const hRow = (values[headerIdx] || []).map(normalize);
  const findCol = (aliases) => {
    const keys = aliases.map(normalize);
    return hRow.findIndex((key) => keys.includes(key));
  };
  const cols = {
    tanggal: findCol(["tanggal", "tgl", "tanggal (mm-dd-yyyy)"]),
    kategori: findCol(["kategori", "category"]),
    subKategori: findCol(["sub kategori", "sub_kategori", "subkategori"]),
    no: findCol(["no", "no.", "nomor"]),
    aplikasi: findCol(["aplikasi", "sistem", "app"]),
    namaAktifitas: findCol([
      "nama aktifitas maximaze uptime",
      "nama aktifitas maximize uptime",
      "nama aktivitas maximaze uptime",
      "nama aktivitas maximize uptime",
      "nama aktifitas",
      "nama aktivitas",
    ]),
    pic: findCol(["pic"]),
    target: findCol(["target"]),
    plan: findCol(["plan"]),
    existing: findCol(["existing"]),
    keterangan: findCol(["keterangan", "ket"]),
    w2Maret: findCol(["w2 maret", "week 2 maret", "minggu 2 maret"]),
    w3Maret: findCol(["w3 maret", "week 3 maret", "minggu 3 maret"]),
    w4Maret: findCol(["w4 maret", "week 4 maret", "minggu 4 maret"]),
    progress7April: findCol(["progress 7 april", "progres 7 april", "7 april"]),
  };
  const defaults = {
    tanggal: 0,
    kategori: 1,
    subKategori: 2,
    no: 3,
    aplikasi: 4,
    namaAktifitas: 5,
    pic: 6,
    target: 7,
    plan: 8,
    existing: 9,
    keterangan: 10,
    w2Maret: 11,
    w3Maret: 12,
    w4Maret: 13,
    progress7April: 14,
  };
  if (usePositionDefaults) {
    Object.keys(defaults).forEach((k) => {
      if (cols[k] === -1) cols[k] = defaults[k];
    });
  }
  return { headerIdx: headerIdx, dataStartIdx: headerIdx + 1, cols: cols };
}

function readUptimeMetaPairs_(ss) {
  const sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_UPTIME_META);
  if (!sheet) return [];
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return [];
  const rows = sheet.getRange(2, 1, lastRow - 1, 2).getValues();
  const pairs = [];
  for (let i = 0; i < rows.length; i++) {
    const kat = String(rows[i][0] || "").trim();
    const sub = String(rows[i][1] || "").trim();
    if (kat && sub)
      pairs.push({ rowNumber: i + 2, kategori: kat, sub_kategori: sub });
  }
  return pairs;
}

function getOrCreateUptimeMetaSheet_(ss) {
  let sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_UPTIME_META);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_UPTIME_META);
    sheet.appendRow(["kategori", "sub_kategori", "updated_at"]);
    sheet.hideSheet();
  }
  return sheet;
}

function readUptimeSheet_(ss, sheet, metaPairs) {
  const emptyOpts = { kategori: [], aplikasi: [], pic: [], existing: [] };
  const items = [];
  const categories = [];
  const catSeen = Object.create(null);
  const subCategories = {};
  const subSeenByCat = {};
  const sets = {
    aplikasi: Object.create(null),
    pic: Object.create(null),
    existing: Object.create(null),
  };

  function registerCatSub(kat, sub) {
    const k = String(kat || "").trim();
    const s = String(sub || "").trim();
    if (k && !catSeen[k.toLowerCase()]) {
      catSeen[k.toLowerCase()] = true;
      categories.push(k);
      subCategories[k] = [];
      subSeenByCat[k.toLowerCase()] = Object.create(null);
    }
    if (k && s) {
      const targetKey =
        Object.keys(subCategories).find(
          (x) => x.toLowerCase() === k.toLowerCase(),
        ) || k;
      const seenMap = subSeenByCat[targetKey.toLowerCase()];
      if (!seenMap[s.toLowerCase()]) {
        seenMap[s.toLowerCase()] = true;
        subCategories[targetKey].push(s);
      }
    }
  }

  let exists = false;
  if (sheet) {
    exists = true;
    const lastRow = sheet.getLastRow();
    if (lastRow >= 2) {
      const numCols = sheet.getLastColumn();
      const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
      // Tab formula memiliki header sebagai sumber pemetaan kolom.
      const layout = detectUptimeLayout_(values, false);
      const cols = layout.cols;
      let lastKat = "";
      let lastSub = "";

      for (let i = layout.dataStartIdx; i < values.length; i++) {
        const r = values[i];
        const rawKat = String(r[cols.kategori] ?? "").trim();
        const rawSub = String(r[cols.subKategori] ?? "").trim();
        const app = String(r[cols.aplikasi] ?? "").trim();
        const act = String(r[cols.namaAktifitas] ?? "").trim();
        const pic = String(r[cols.pic] ?? "").trim();
        const tgl = formatRefDateCell_(r[cols.tanggal]);
        if (!rawKat && !rawSub && !app && !act && !tgl) continue;

        if (rawKat && rawKat.toLowerCase() !== lastKat.toLowerCase()) lastSub = "";
        const kat = rawKat || lastKat;
        const sub = rawSub || lastSub;
        if (kat) lastKat = kat;
        if (sub) lastSub = sub;

        const existing = String(r[cols.existing] ?? "").trim();
        registerCatSub(kat, sub);
        if (app) sets.aplikasi[app] = true;
        if (pic) sets.pic[pic] = true;
        if (existing) sets.existing[existing] = true;

        items.push({
          rowNumber: i + 1,
          tanggal: tgl,
          kategori: kat,
          sub_kategori: sub,
          no:
            r[cols.no] === "" || r[cols.no] === undefined
              ? items.length + 1
              : r[cols.no],
          aplikasi: app,
          nama_aktifitas: act,
          pic: pic,
          target: String(r[cols.target] ?? "").trim(),
          plan: String(r[cols.plan] ?? "").trim(),
          existing: existing,
          keterangan: String(r[cols.keterangan] ?? "").trim(),
          w2_maret: String(r[cols.w2Maret] ?? "").trim(),
          w3_maret: String(r[cols.w3Maret] ?? "").trim(),
          w4_maret: String(r[cols.w4Maret] ?? "").trim(),
          progress_7_april: String(r[cols.progress7April] ?? "").trim(),
        });
      }
    }
  }

  (metaPairs || []).forEach((p) => registerCatSub(p.kategori, p.sub_kategori));

  return {
    exists: exists,
    items: items,
    categories: categories,
    subCategories: subCategories,
    options: {
      kategori: categories.slice(),
      aplikasi: Object.keys(sets.aplikasi).sort(),
      pic: Object.keys(sets.pic).sort(),
      existing: Object.keys(sets.existing).sort(),
    },
  };
}

function detectCatatanUptimeLayout_(values) {
  let headerIdx = -1;
  const maxScan = Math.min(values.length - 1, 10);
  for (let r = 0; r <= maxScan; r++) {
    const low = (values[r] || []).map(normHeaderKey_);
    if (
      low.indexOf("nama catatan") !== -1 ||
      low.indexOf("isi catatan") !== -1
    ) {
      headerIdx = r;
      break;
    }
  }
  if (headerIdx === -1) headerIdx = 0;
  const hRow = (values[headerIdx] || []).map(normHeaderKey_);
  const findCol = (aliases) => {
    for (let c = 0; c < hRow.length; c++) {
      if (aliases.indexOf(hRow[c]) !== -1) return c;
    }
    return -1;
  };
  const tanggalCol = findCol(["tanggal", "tgl", "date"]);
  const namaCol = findCol(["nama catatan", "judul catatan", "judul"]);
  const linkCol = findCol(["link", "url", "tautan"]);
  const isiCol = findCol(["isi catatan", "isi", "catatan", "deskripsi"]);
  return {
    headerIdx: headerIdx,
    dataStartIdx: headerIdx + 1,
    cols: {
      tanggal: tanggalCol !== -1 ? tanggalCol : 0,
      nama: namaCol !== -1 ? namaCol : 1,
      link: linkCol !== -1 ? linkCol : 2,
      isi: isiCol !== -1 ? isiCol : 3,
    },
  };
}

function readCatatanUptimeSheet_(sheet) {
  if (!sheet) return { exists: false, items: [] };
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return { exists: true, items: [] };

  const numCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(4, sheet.getLastColumn()),
  );
  const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
  const layout = detectCatatanUptimeLayout_(values);
  const cols = layout.cols;

  let richLinks = null;
  let linkFormulas = null;
  const countRows = Math.max(0, lastRow - layout.dataStartIdx);
  if (countRows > 0 && cols.link < numCols) {
    const linkRange = sheet.getRange(
      layout.dataStartIdx + 1,
      cols.link + 1,
      countRows,
      1,
    );
    if (typeof linkRange.getRichTextValues === "function")
      richLinks = linkRange.getRichTextValues();
    if (typeof linkRange.getFormulas === "function")
      linkFormulas = linkRange.getFormulas();
  }

  const items = [];
  for (let i = layout.dataStartIdx; i < values.length; i++) {
    const r = values[i];
    const tanggal = formatRefDateCell_(r[cols.tanggal]);
    const nama = String(r[cols.nama] || "").trim();
    const linkText = String(r[cols.link] || "").trim();
    const isi = String(r[cols.isi] || "").trim();
    if (!tanggal && !nama && !linkText && !isi) continue;

    const relIdx = i - layout.dataStartIdx;
    const rt = richLinks && richLinks[relIdx] ? richLinks[relIdx][0] : null;
    const lf =
      linkFormulas && linkFormulas[relIdx] ? linkFormulas[relIdx][0] : "";
    let linkUrl = extractLinkUrlFromCell_(rt, lf);
    if (!linkUrl && /^https?:\/\//i.test(linkText)) {
      linkUrl = linkText;
    }

    items.push({
      rowNumber: i + 1,
      no: items.length + 1,
      tanggal: tanggal,
      nama_catatan: nama,
      link: linkText,
      link_url: linkUrl,
      isi_catatan: isi,
    });
  }
  return { exists: true, items: items.reverse() };
}

function handleGetUptime_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const uptimeSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_UPTIME_READ,
    sheetMap,
  );
  const notesSheet = findSheetByNameFlexible_(
    ss,
    CONFIG.SHEET_UPTIME_CATATAN,
    sheetMap,
  );
  const metaPairs = readUptimeMetaPairs_(ss);

  const upRes = readUptimeSheet_(ss, uptimeSheet, metaPairs);
  const noteRes = readCatatanUptimeSheet_(notesSheet);

  return {
    ok: true,
    exists: upRes.exists,
    notesExists: noteRes.exists,
    items: upRes.items,
    categories: upRes.categories,
    subCategories: upRes.subCategories,
    options: upRes.options,
    notes: noteRes.items,
  };
}

function handleSaveUptime_(req, session) {
  const d = req.data || {};
  const kat = String(d.kategori || "").trim();
  const sub = String(d.sub_kategori || "").trim();
  const app = String(d.aplikasi || "").trim();
  const act = String(d.nama_aktifitas || "").trim();
  if (!kat || !sub || (!app && !act)) {
    throw makeError_(
      400,
      "Kategori, Sub Kategori, dan minimal Aplikasi atau Nama Aktifitas wajib diisi.",
    );
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_UPTIME);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_UPTIME);
    sheet.appendRow(UPTIME_DEFAULT_HEADERS);
  }
  const lastRow = sheet.getLastRow();
  const numCols = Math.max(15, sheet.getLastColumn());
  const values =
    lastRow >= 1 ? sheet.getRange(1, 1, lastRow, numCols).getValues() : [];
  const layout = detectUptimeLayout_(values);
  const cols = layout.cols;

  const rNum = Number(d.rowNumber);
  const isEdit = rNum > layout.dataStartIdx && rNum <= lastRow;
  let targetRow = rNum;
  if (!isEdit) {
    targetRow =
      findLastFilledRowByCols_(values, layout.dataStartIdx, [
        cols.kategori,
        cols.subKategori,
        cols.aplikasi,
        cols.namaAktifitas,
      ]) + 1;
    if (sheet.getMaxColumns() < 15) {
      sheet.insertColumnsAfter(
        sheet.getMaxColumns(),
        15 - sheet.getMaxColumns(),
      );
    }
    const existingNo = d.no || Math.max(1, targetRow - layout.dataStartIdx);
    writeCellPreservingFormulas_Single_(
      sheet,
      targetRow,
      cols.no + 1,
      existingNo,
    );
  }

  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.tanggal + 1,
    d.tanggal
      ? parseDateForSheet_(d.tanggal)
      : formatWibDate_(new Date(), false),
  );
  writeCellPreservingFormula_(sheet, targetRow, cols.kategori + 1, kat);
  writeCellPreservingFormula_(sheet, targetRow, cols.subKategori + 1, sub);
  writeCellPreservingFormula_(sheet, targetRow, cols.aplikasi + 1, app);
  writeCellPreservingFormula_(sheet, targetRow, cols.namaAktifitas + 1, act);
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.pic + 1,
    String(d.pic || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.target + 1,
    String(d.target || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.plan + 1,
    String(d.plan || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.existing + 1,
    String(d.existing || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.keterangan + 1,
    String(d.keterangan || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.w2Maret + 1,
    String(d.w2_maret || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.w3Maret + 1,
    String(d.w3_maret || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.w4Maret + 1,
    String(d.w4_maret || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.progress7April + 1,
    String(d.progress_7_april || "").trim(),
  );

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_UPTIME" : "CREATE_UPTIME",
    sheet.getName(),
    "R" + targetRow,
    sub + " · " + (app || act).slice(0, 60),
  );
  return { ok: true, rowNumber: targetRow };
}

function writeCellPreservingFormulas_Single_(
  sheet,
  rowNum,
  colNum1Based,
  value,
) {
  writeCellPreservingFormula_(sheet, rowNum, colNum1Based, value);
}

function handleDeleteUptime_(req, session) {
  return deleteFlatRow_(
    CONFIG.SHEET_UPTIME,
    req.rowNumber,
    session,
    "DELETE_UPTIME",
  );
}

function handleSaveUptimeSubCategory_(req, session) {
  const mode = String(req.mode || "create").toLowerCase();
  const kat = String(req.kategori || "").trim();
  const sub = String(req.sub_kategori || "").trim();
  const oldSub = String(req.old_sub_kategori || "").trim();

  if (!kat || !sub) {
    throw makeError_(400, "Kategori dan Sub Kategori wajib diisi.");
  }
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const metaSheet = getOrCreateUptimeMetaSheet_(ss);
  const metaLast = metaSheet.getLastRow();
  const metaRows =
    metaLast >= 2 ? metaSheet.getRange(2, 1, metaLast - 1, 2).getValues() : [];

  if (mode === "rename") {
    if (!oldSub) throw makeError_(400, "Nama sub kategori lama wajib diisi.");
    const sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_UPTIME);
    if (sheet && sheet.getLastRow() >= 2) {
      const lastRow = sheet.getLastRow();
      const numCols = Math.max(15, sheet.getLastColumn());
      const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
      const layout = detectUptimeLayout_(values);
      let lastKat = "";
      for (let i = layout.dataStartIdx; i < values.length; i++) {
        const rawKat = String(values[i][layout.cols.kategori] || "").trim();
        const rowKat = rawKat || lastKat;
        if (rawKat) lastKat = rawKat;
        const rowSub = String(values[i][layout.cols.subKategori] || "").trim();
        if (
          rowKat.toLowerCase() === kat.toLowerCase() &&
          rowSub.toLowerCase() === oldSub.toLowerCase()
        ) {
          writeCellPreservingFormula_(
            sheet,
            i + 1,
            layout.cols.subKategori + 1,
            sub,
          );
        }
      }
    }
    let foundMeta = false;
    for (let m = 0; m < metaRows.length; m++) {
      if (
        String(metaRows[m][0] || "")
          .trim()
          .toLowerCase() === kat.toLowerCase() &&
        String(metaRows[m][1] || "")
          .trim()
          .toLowerCase() === oldSub.toLowerCase()
      ) {
        metaSheet.getRange(m + 2, 2, 1, 2).setValues([[sub, nowIso_()]]);
        foundMeta = true;
      }
    }
    if (!foundMeta) metaSheet.appendRow([kat, sub, nowIso_()]);
    writeAudit_(
      session.username,
      "RENAME_UPTIME_SUBCAT",
      CONFIG.SHEET_UPTIME,
      kat,
      oldSub + " -> " + sub,
    );
    return { ok: true };
  }

  // Create mode
  const existsMeta = metaRows.some(
    (r) =>
      String(r[0] || "")
        .trim()
        .toLowerCase() === kat.toLowerCase() &&
      String(r[1] || "")
        .trim()
        .toLowerCase() === sub.toLowerCase(),
  );
  if (!existsMeta) {
    metaSheet.appendRow([kat, sub, nowIso_()]);
  }
  if (
    req.initialData &&
    (req.initialData.aplikasi || req.initialData.nama_aktifitas)
  ) {
    handleSaveUptime_(
      {
        data: Object.assign({}, req.initialData, {
          kategori: kat,
          sub_kategori: sub,
        }),
      },
      session,
    );
  }
  writeAudit_(
    session.username,
    "CREATE_UPTIME_SUBCAT",
    CONFIG.SHEET_UPTIME,
    kat,
    sub,
  );
  return { ok: true };
}

function handleDeleteUptimeSubCategory_(req, session) {
  const kat = String(req.kategori || "").trim();
  const sub = String(req.sub_kategori || "").trim();
  if (!kat || !sub)
    throw makeError_(400, "Kategori dan Sub Kategori wajib diisi.");

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_UPTIME);
  if (sheet && sheet.getLastRow() >= 2) {
    const lastRow = sheet.getLastRow();
    const numCols = Math.max(15, sheet.getLastColumn());
    const values = sheet.getRange(1, 1, lastRow, numCols).getValues();
    const layout = detectUptimeLayout_(values);
    const rowsToDelete = [];
    let lastKat = "";
    for (let i = layout.dataStartIdx; i < values.length; i++) {
      const rawKat = String(values[i][layout.cols.kategori] || "").trim();
      const rowKat = rawKat || lastKat;
      if (rawKat) lastKat = rawKat;
      const rowSub = String(values[i][layout.cols.subKategori] || "").trim();
      if (
        rowKat.toLowerCase() === kat.toLowerCase() &&
        rowSub.toLowerCase() === sub.toLowerCase()
      ) {
        rowsToDelete.push(i + 1);
      }
    }
    for (let k = rowsToDelete.length - 1; k >= 0; k--) {
      safeDeleteRow_(sheet, rowsToDelete[k]);
    }
  }

  const metaSheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_UPTIME_META);
  if (metaSheet && metaSheet.getLastRow() >= 2) {
    const metaRows = metaSheet
      .getRange(2, 1, metaSheet.getLastRow() - 1, 2)
      .getValues();
    for (let m = metaRows.length - 1; m >= 0; m--) {
      if (
        String(metaRows[m][0] || "")
          .trim()
          .toLowerCase() === kat.toLowerCase() &&
        String(metaRows[m][1] || "")
          .trim()
          .toLowerCase() === sub.toLowerCase()
      ) {
        metaSheet.deleteRow(m + 2);
      }
    }
  }
  writeAudit_(
    session.username,
    "DELETE_UPTIME_SUBCAT",
    CONFIG.SHEET_UPTIME,
    kat,
    sub,
  );
  return { ok: true };
}

function handleSaveCatatanUptime_(req, session) {
  const d = req.data || {};
  const nama = String(d.nama_catatan || "").trim();
  const isi = String(d.isi_catatan || "").trim();
  if (!nama && !isi) {
    throw makeError_(400, "Minimal isi Nama Catatan atau Isi Catatan.");
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = findSheetByNameFlexible_(ss, CONFIG.SHEET_UPTIME_CATATAN);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_UPTIME_CATATAN);
    sheet.appendRow(CATATAN_UPTIME_DEFAULT_HEADERS);
  }
  const lastRow = sheet.getLastRow();
  const numCols = Math.max(4, sheet.getLastColumn());
  const values =
    lastRow >= 1 ? sheet.getRange(1, 1, lastRow, numCols).getValues() : [];
  const layout = detectCatatanUptimeLayout_(values);
  const cols = layout.cols;

  const rNum = Number(d.rowNumber);
  const isEdit = rNum > layout.dataStartIdx && rNum <= lastRow;
  const targetRow = isEdit
    ? rNum
    : findLastFilledRowByCols_(values, layout.dataStartIdx, [
        cols.tanggal,
        cols.nama,
        cols.link,
        cols.isi,
      ]) + 1;

  if (sheet.getMaxColumns() < 4) {
    sheet.insertColumnsAfter(sheet.getMaxColumns(), 4 - sheet.getMaxColumns());
  }

  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.tanggal + 1,
    d.tanggal
      ? parseDateForSheet_(d.tanggal)
      : formatWibDate_(new Date(), false),
  );
  writeCellPreservingFormula_(sheet, targetRow, cols.nama + 1, nama);
  writeReferensiLinkCell_(
    sheet,
    targetRow,
    cols.link + 1,
    String(d.link || "").trim(),
    String(d.link_url || "").trim(),
  );
  writeCellPreservingFormula_(sheet, targetRow, cols.isi + 1, isi);

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_CATATAN_UPTIME" : "CREATE_CATATAN_UPTIME",
    sheet.getName(),
    "R" + targetRow,
    (nama || isi).slice(0, 80),
  );
  return { ok: true, rowNumber: targetRow };
}

function handleDeleteCatatanUptime_(req, session) {
  return deleteFlatRow_(
    CONFIG.SHEET_UPTIME_CATATAN,
    req.rowNumber,
    session,
    "DELETE_CATATAN_UPTIME",
  );
}

// ============================================================================
// MODUL 10: CAPACITY PLANNING ("Capacity Planning")
// Format 2-Row Header (Baris 1 Group + Baris 2 Subheader, Baris 3+ Data):
// A: No | B: Tanggal (mm-dd-yyyy) | C: Aplikasi | D: User ID | E: Item |
// F: Volume | G: IP Address | H-I: Storage (Size, Usage) |
// J-K: CPU (Size, Usage) | L-M: Memory (Size, Usage)
// ============================================================================

const CAPACITY_ROW1_HEADERS = [
  "No",
  "Tanggal\n(mm-dd-yyyy)",
  "Aplikasi",
  "User ID\n(Jumlah User)",
  "Item\n(Frek Transaksi)",
  "Volume\n(Total Nominal)",
  "IP Address",
  "Storage",
  "",
  "CPU",
  "",
  "Memory",
  "",
];

const CAPACITY_ROW2_HEADERS = [
  "",
  "",
  "",
  "",
  "",
  "",
  "",
  "Size",
  "Usage",
  "Size",
  "Usage",
  "Size",
  "Usage",
];

function findCapacitySheet_(ss, sheetMap) {
  const aliases = CONFIG.CAPACITY_SHEET_ALIASES || [CONFIG.SHEET_CAPACITY];
  for (let i = 0; i < aliases.length; i++) {
    const hit = findSheetByNameFlexible_(ss, aliases[i], sheetMap);
    if (hit) return hit;
  }
  const sheets = ss.getSheets();
  for (let i = 0; i < sheets.length; i++) {
    const low = sheets[i].getName().trim().toLowerCase();
    if (low.indexOf("capacity") !== -1 || low.indexOf("kapasitas") !== -1) {
      return sheets[i];
    }
  }
  return null;
}

function getOrCreateCapacitySheet_(ss) {
  let sheet = findCapacitySheet_(ss);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_CAPACITY);
    sheet
      .getRange(1, 1, 1, CAPACITY_ROW1_HEADERS.length)
      .setValues([CAPACITY_ROW1_HEADERS]);
    sheet
      .getRange(2, 1, 1, CAPACITY_ROW2_HEADERS.length)
      .setValues([CAPACITY_ROW2_HEADERS]);
    try {
      for (let c = 1; c <= 7; c++) sheet.getRange(1, c, 2, 1).mergeVertically();
      sheet.getRange(1, 8, 1, 2).mergeAcross();
      sheet.getRange(1, 10, 1, 2).mergeAcross();
      sheet.getRange(1, 12, 1, 2).mergeAcross();
    } catch (e) {}
  }
  return sheet;
}

function detectCapacityLayout_(values) {
  let headerIdx = -1;
  const maxScan = Math.min(values.length - 1, 8);
  for (let r = 0; r <= maxScan; r++) {
    const low = (values[r] || []).map(normHeaderKey_);
    const hasCore = low.some(
      (x) =>
        x === "tanggal" ||
        x.indexOf("tanggal") === 0 ||
        x === "aplikasi" ||
        x === "ip address",
    );
    const hasMetrics = low.some(
      (x) =>
        x === "storage" ||
        x === "cpu" ||
        x === "memory" ||
        x.indexOf("user") === 0,
    );
    if (hasCore && hasMetrics) {
      headerIdx = r;
      break;
    }
  }
  if (headerIdx === -1) headerIdx = 0;

  const hRow = (values[headerIdx] || []).map(normHeaderKey_);
  const nextRow =
    headerIdx + 1 < values.length
      ? (values[headerIdx + 1] || []).map(normHeaderKey_)
      : [];
  const hasSubRow = nextRow.some((x) => x === "size" || x === "usage");
  const subRowIdx = hasSubRow ? headerIdx + 1 : -1;
  const dataStartIdx = hasSubRow ? headerIdx + 2 : headerIdx + 1;

  const findPrefixCol = (aliases) => {
    for (let c = 0; c < hRow.length; c++) {
      const h = hRow[c];
      for (let k = 0; k < aliases.length; k++) {
        if (h === aliases[k] || h.indexOf(aliases[k]) === 0) return c;
      }
    }
    return -1;
  };

  const findPairCols = (groupKey, defSizeCol) => {
    let gCol = findPrefixCol([groupKey]);
    if (gCol === -1) gCol = defSizeCol;
    let sCol = gCol;
    let uCol = gCol + 1;
    if (hasSubRow) {
      const candidates = [gCol, gCol + 1];
      candidates.forEach((c) => {
        if (c < nextRow.length) {
          if (nextRow[c] === "size") sCol = c;
          if (nextRow[c] === "usage") uCol = c;
        }
      });
    }
    return { size: sCol, usage: uCol };
  };

  const noCol = findPrefixCol(["no", "no."]);
  const tanggalCol = findPrefixCol(["tanggal", "tgl", "date"]);
  const appCol = findPrefixCol(["aplikasi", "sistem", "application"]);
  const userCol = findPrefixCol(["user id", "jumlah user", "user"]);
  const itemCol = findPrefixCol(["item", "frek"]);
  const volumeCol = findPrefixCol(["volume", "total nominal"]);
  const ipCol = findPrefixCol(["ip address", "ip"]);

  const hasAppCol = appCol !== -1;
  const shift = hasAppCol ? 0 : -1;
  const stPair = findPairCols("storage", Math.max(0, 7 + shift));
  const cpuPair = findPairCols("cpu", Math.max(0, 9 + shift));
  const memPair = findPairCols("memory", Math.max(0, 11 + shift));

  return {
    headerIdx: headerIdx,
    subRowIdx: subRowIdx,
    dataStartIdx: dataStartIdx,
    hasAplikasiCol: hasAppCol,
    cols: {
      no: noCol !== -1 ? noCol : 0,
      tanggal: tanggalCol !== -1 ? tanggalCol : 1,
      aplikasi: appCol,
      userId: userCol !== -1 ? userCol : hasAppCol ? 3 : 2,
      item: itemCol !== -1 ? itemCol : hasAppCol ? 4 : 3,
      volume: volumeCol !== -1 ? volumeCol : hasAppCol ? 5 : 4,
      ipAddress: ipCol !== -1 ? ipCol : hasAppCol ? 6 : 5,
      storageSize: stPair.size,
      storageUsage: stPair.usage,
      cpuSize: cpuPair.size,
      cpuUsage: cpuPair.usage,
      memorySize: memPair.size,
      memoryUsage: memPair.usage,
    },
  };
}

function getCapacityMergeCols_(cols) {
  const arr = [cols.no, cols.tanggal];
  if (cols.aplikasi !== -1) arr.push(cols.aplikasi);
  arr.push(cols.userId, cols.item, cols.volume);
  return arr.filter((c, idx, self) => c >= 0 && self.indexOf(c) === idx);
}

function inspectCapacityBlockMerges_(
  sheet,
  dataStartRow1Based,
  totalRows,
  leftCols0,
) {
  const ownerStartByRow = Object.create(null);
  const spanByStartRow = Object.create(null);
  if (!sheet || totalRows <= 0 || !leftCols0.length) {
    return { ownerStartByRow: ownerStartByRow, spanByStartRow: spanByStartRow };
  }
  const maxLeftCol1 = Math.max.apply(null, leftCols0) + 1;
  const rng = sheet.getRange(dataStartRow1Based, 1, totalRows, maxLeftCol1);
  if (typeof rng.getMergedRanges !== "function") {
    return { ownerStartByRow: ownerStartByRow, spanByStartRow: spanByStartRow };
  }
  const merged = rng.getMergedRanges();
  for (let m = 0; m < merged.length; m++) {
    const mr = merged[m];
    const r1 = mr.getRow();
    const r2 = mr.getLastRow();
    if (r2 <= r1) continue;
    spanByStartRow[r1] = Math.max(spanByStartRow[r1] || r1, r2);
    for (let r = r1; r <= r2; r++) {
      if (!ownerStartByRow[r] || ownerStartByRow[r] > r1) {
        ownerStartByRow[r] = r1;
      }
    }
  }
  return { ownerStartByRow: ownerStartByRow, spanByStartRow: spanByStartRow };
}

function readCapacitySheet_(sheet) {
  if (!sheet) return { exists: false, items: [], apps: [], maxDataEndRow: 0 };
  const lastRow = sheet.getLastRow();
  if (lastRow < 2)
    return { exists: true, items: [], apps: [], maxDataEndRow: lastRow };

  const numCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(13, sheet.getLastColumn()),
  );
  const range = sheet.getRange(1, 1, lastRow, numCols);
  const values = range.getValues();
  const dispValues =
    typeof range.getDisplayValues === "function"
      ? range.getDisplayValues()
      : values;
  const layout = detectCapacityLayout_(values);
  const cols = layout.cols;

  const dataRowCount = Math.max(0, lastRow - layout.dataStartIdx);
  const leftCols = getCapacityMergeCols_(cols);
  const mergeInfo = inspectCapacityBlockMerges_(
    sheet,
    layout.dataStartIdx + 1,
    dataRowCount,
    leftCols,
  );

  const blocks = [];
  const appSeen = Object.create(null);
  const apps = [];
  let currentBlock = null;
  let lastApp = "";
  let maxDataEndRow = layout.dataStartIdx;

  function flushBlock(blk) {
    if (!blk) return;
    const hasLeft = !!(
      blk.noRaw ||
      blk.tanggal ||
      blk.rawApp ||
      blk.user_id ||
      blk.item ||
      blk.volume
    );
    const nonEmptyServers = blk.servers.filter(
      (sv) =>
        !!(
          sv.ip_address ||
          sv.storage_size ||
          sv.storage_usage ||
          sv.cpu_size ||
          sv.cpu_usage ||
          sv.memory_size ||
          sv.memory_usage
        ),
    );
    if (!hasLeft && nonEmptyServers.length === 0) return;

    const finalApp = blk.aplikasi || lastApp || "BNIdirect Cash";
    if (blk.aplikasi) lastApp = blk.aplikasi;
    if (finalApp && !appSeen[finalApp.toLowerCase()]) {
      appSeen[finalApp.toLowerCase()] = true;
      apps.push(finalApp);
    }

    const finalServers =
      nonEmptyServers.length > 0
        ? nonEmptyServers
        : [
            {
              rowNumber: blk.rowNumber,
              ip_address: "",
              storage_size: "",
              storage_usage: "",
              cpu_size: "",
              cpu_usage: "",
              memory_size: "",
              memory_usage: "",
            },
          ];
    const primary = finalServers[0];
    if (blk.blockEndRow > maxDataEndRow) maxDataEndRow = blk.blockEndRow;

    blocks.push({
      rowNumber: blk.rowNumber,
      blockEndRow: blk.blockEndRow,
      no:
        blk.noRaw === "" || blk.noRaw === undefined
          ? blocks.length + 1
          : blk.noRaw,
      tanggal: blk.tanggal,
      aplikasi: finalApp,
      user_id: blk.user_id,
      item: blk.item,
      volume: blk.volume,
      servers: finalServers,
      ip_address: primary.ip_address,
      storage_size: primary.storage_size,
      storage_usage: primary.storage_usage,
      cpu_size: primary.cpu_size,
      cpu_usage: primary.cpu_usage,
      memory_size: primary.memory_size,
      memory_usage: primary.memory_usage,
    });
  }

  for (let i = layout.dataStartIdx; i < values.length; i++) {
    const r = values[i];
    const dr = dispValues[i] || r;
    const rowNum = i + 1;
    const cellText = (idx) => {
      if (idx < 0 || idx >= r.length) return "";
      const dv = String(
        dr[idx] !== undefined && dr[idx] !== null ? dr[idx] : "",
      ).trim();
      if (dv !== "") return dv;
      return String(
        r[idx] !== undefined && r[idx] !== null ? r[idx] : "",
      ).trim();
    };

    const rawNo =
      r[cols.no] !== undefined && r[cols.no] !== null ? r[cols.no] : "";
    const noText = cellText(cols.no);
    const tgl = formatRefDateCell_(r[cols.tanggal]);
    const rawApp = cols.aplikasi !== -1 ? cellText(cols.aplikasi) : "";
    const userId = cellText(cols.userId);
    const itemFrek = cellText(cols.item);
    const volume = cellText(cols.volume);

    const svRow = {
      rowNumber: rowNum,
      ip_address: cellText(cols.ipAddress),
      storage_size: cellText(cols.storageSize),
      storage_usage: cellText(cols.storageUsage),
      cpu_size: cellText(cols.cpuSize),
      cpu_usage: cellText(cols.cpuUsage),
      memory_size: cellText(cols.memorySize),
      memory_usage: cellText(cols.memoryUsage),
    };
    const hasServerData = !!(
      svRow.ip_address ||
      svRow.storage_size ||
      svRow.storage_usage ||
      svRow.cpu_size ||
      svRow.cpu_usage ||
      svRow.memory_size ||
      svRow.memory_usage
    );
    const hasLeftData = !!(
      noText ||
      tgl ||
      rawApp ||
      userId ||
      itemFrek ||
      volume
    );
    const mergeOwner = mergeInfo.ownerStartByRow[rowNum];
    const isWithinCurrentMerge = !!(
      currentBlock && mergeOwner === currentBlock.rowNumber
    );
    const isUnmergedSubRow = !!(
      currentBlock &&
      !hasLeftData &&
      hasServerData &&
      !mergeOwner
    );

    if (
      !isWithinCurrentMerge &&
      !isUnmergedSubRow &&
      !hasLeftData &&
      !hasServerData
    ) {
      flushBlock(currentBlock);
      currentBlock = null;
      lastApp = "";
      continue;
    }

    if (isWithinCurrentMerge || isUnmergedSubRow) {
      currentBlock.servers.push(svRow);
      if (rowNum > currentBlock.blockEndRow) currentBlock.blockEndRow = rowNum;
      continue;
    }

    flushBlock(currentBlock);
    const mergeSpanEnd = mergeInfo.spanByStartRow[rowNum] || rowNum;
    currentBlock = {
      rowNumber: rowNum,
      blockEndRow: Math.max(rowNum, mergeSpanEnd),
      noRaw: noText ? rawNo : "",
      tanggal: tgl,
      rawApp: rawApp,
      aplikasi: rawApp,
      user_id: userId,
      item: itemFrek,
      volume: volume,
      servers: [svRow],
    };
  }
  flushBlock(currentBlock);

  return {
    exists: true,
    items: blocks,
    apps: apps,
    maxDataEndRow: maxDataEndRow,
  };
}

function handleGetCapacity_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const sheet = findCapacitySheet_(ss, sheetMap);
  const res = readCapacitySheet_(sheet);
  return {
    ok: true,
    exists: res.exists,
    sheetName: sheet ? sheet.getName() : CONFIG.SHEET_CAPACITY,
    apps: res.apps,
    items: res.items,
  };
}

function normalizeCapacityServersInput_(d) {
  const arr = Array.isArray(d.servers) ? d.servers : [];
  const parsed = arr.map((s) => ({
    ip_address: String((s && s.ip_address) || "").trim(),
    storage_size: String((s && s.storage_size) || "").trim(),
    storage_usage: String((s && s.storage_usage) || "").trim(),
    cpu_size: String((s && s.cpu_size) || "").trim(),
    cpu_usage: String((s && s.cpu_usage) || "").trim(),
    memory_size: String((s && s.memory_size) || "").trim(),
    memory_usage: String((s && s.memory_usage) || "").trim(),
  }));
  const nonEmpty = parsed.filter(
    (sv) =>
      !!(
        sv.ip_address ||
        sv.storage_size ||
        sv.storage_usage ||
        sv.cpu_size ||
        sv.cpu_usage ||
        sv.memory_size ||
        sv.memory_usage
      ),
  );
  if (nonEmpty.length > 0) return nonEmpty;
  return [
    {
      ip_address: String(d.ip_address || "").trim(),
      storage_size: String(d.storage_size || "").trim(),
      storage_usage: String(d.storage_usage || "").trim(),
      cpu_size: String(d.cpu_size || "").trim(),
      cpu_usage: String(d.cpu_usage || "").trim(),
      memory_size: String(d.memory_size || "").trim(),
      memory_usage: String(d.memory_usage || "").trim(),
    },
  ];
}

function writeServerMetricsRow_(sheet, rowNum, cols, sv) {
  writeCellPreservingFormula_(sheet, rowNum, cols.ipAddress + 1, sv.ip_address);
  writeCellPreservingFormula_(
    sheet,
    rowNum,
    cols.storageSize + 1,
    sv.storage_size,
  );
  writeCellPreservingFormula_(
    sheet,
    rowNum,
    cols.storageUsage + 1,
    sv.storage_usage,
  );
  writeCellPreservingFormula_(sheet, rowNum, cols.cpuSize + 1, sv.cpu_size);
  writeCellPreservingFormula_(sheet, rowNum, cols.cpuUsage + 1, sv.cpu_usage);
  writeCellPreservingFormula_(
    sheet,
    rowNum,
    cols.memorySize + 1,
    sv.memory_size,
  );
  writeCellPreservingFormula_(
    sheet,
    rowNum,
    cols.memoryUsage + 1,
    sv.memory_usage,
  );
}

function applyCapacityBlockVerticalMerges_(
  sheet,
  leftCols0,
  startRow,
  spanLen,
) {
  if (spanLen <= 1) return;
  leftCols0.forEach((c0) => {
    const rng = sheet.getRange(startRow, c0 + 1, spanLen, 1);
    try {
      if (typeof rng.breakApart === "function") rng.breakApart();
      rng.mergeVertically();
    } catch (e) {}
  });
}

function handleSaveCapacity_(req, session) {
  const d = req.data || {};
  const appName = String(d.aplikasi || "").trim();
  if (!appName) {
    throw makeError_(400, "Nama Aplikasi wajib diisi.");
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = getOrCreateCapacitySheet_(ss);
  const lastRow = sheet.getLastRow();
  const numCols = Math.max(13, sheet.getLastColumn());
  const values =
    lastRow >= 1 ? sheet.getRange(1, 1, lastRow, numCols).getValues() : [];
  const layout = detectCapacityLayout_(values);
  const cols = layout.cols;
  const leftCols = getCapacityMergeCols_(cols);
  const servers = normalizeCapacityServersInput_(d);
  const newSpan = servers.length;

  const rNum = Number(d.rowNumber);
  const isEdit = rNum > layout.dataStartIdx && rNum <= lastRow;
  let targetStart = rNum;
  let oldEnd = rNum;

  if (!isEdit) {
    const existing = readCapacitySheet_(sheet);
    targetStart = Math.max(
      layout.dataStartIdx + 1,
      (existing.maxDataEndRow || layout.dataStartIdx) + 1,
    );
    oldEnd = targetStart;
    if (sheet.getMaxColumns() < 13) {
      sheet.insertColumnsAfter(
        sheet.getMaxColumns(),
        13 - sheet.getMaxColumns(),
      );
    }
    const autoNo = d.no
      ? d.no
      : (existing.items ? existing.items.length : 0) + 1;
    writeCellPreservingFormula_(sheet, targetStart, cols.no + 1, autoNo);
  } else {
    const dataRowCount = Math.max(0, lastRow - layout.dataStartIdx);
    const mergeInfo = inspectCapacityBlockMerges_(
      sheet,
      layout.dataStartIdx + 1,
      dataRowCount,
      leftCols,
    );
    oldEnd = Math.max(
      rNum,
      Number(d.blockEndRow || 0),
      mergeInfo.spanByStartRow[rNum] || rNum,
    );
    const oldSpan = oldEnd - rNum + 1;
    if (newSpan > oldSpan) {
      leftCols.forEach((c0) => {
        try {
          const mr = sheet.getRange(targetStart, c0 + 1, oldSpan, 1);
          if (typeof mr.breakApart === "function") mr.breakApart();
        } catch (e) {}
      });
      sheet.insertRowsAfter(oldEnd, newSpan - oldSpan);
      oldEnd = targetStart + newSpan - 1;
    }
    if (d.no !== undefined && String(d.no).trim() !== "") {
      writeCellPreservingFormula_(
        sheet,
        targetStart,
        cols.no + 1,
        String(d.no).trim(),
      );
    }
  }

  const tglVal = d.tanggal
    ? parseDateForSheet_(d.tanggal)
    : formatWibDate_(new Date(), false);
  writeCellPreservingFormula_(sheet, targetStart, cols.tanggal + 1, tglVal);
  if (cols.aplikasi !== -1) {
    writeCellPreservingFormula_(sheet, targetStart, cols.aplikasi + 1, appName);
  }
  writeCellPreservingFormula_(
    sheet,
    targetStart,
    cols.userId + 1,
    String(d.user_id || ""),
  );
  writeCellPreservingFormula_(
    sheet,
    targetStart,
    cols.item + 1,
    String(d.item || ""),
  );
  writeCellPreservingFormula_(
    sheet,
    targetStart,
    cols.volume + 1,
    String(d.volume || ""),
  );

  for (let idx = 0; idx < newSpan; idx++) {
    writeServerMetricsRow_(sheet, targetStart + idx, cols, servers[idx]);
  }
  if (isEdit && newSpan < oldEnd - targetStart + 1) {
    const emptySv = {
      ip_address: "",
      storage_size: "",
      storage_usage: "",
      cpu_size: "",
      cpu_usage: "",
      memory_size: "",
      memory_usage: "",
    };
    for (let r = targetStart + newSpan; r <= oldEnd; r++) {
      writeServerMetricsRow_(sheet, r, cols, emptySv);
    }
  }

  const finalSpan = Math.max(
    newSpan,
    isEdit ? oldEnd - targetStart + 1 : newSpan,
  );
  if (finalSpan > 1 && (!isEdit || newSpan > 1)) {
    applyCapacityBlockVerticalMerges_(sheet, leftCols, targetStart, finalSpan);
  }

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_CAPACITY" : "CREATE_CAPACITY",
    sheet.getName(),
    "R" +
      targetStart +
      (finalSpan > 1 ? "-R" + (targetStart + finalSpan - 1) : ""),
    appName + " (" + newSpan + " server)",
  );
  return {
    ok: true,
    rowNumber: targetStart,
    blockEndRow: targetStart + finalSpan - 1,
    sheetName: sheet.getName(),
  };
}

function handleDeleteCapacity_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findCapacitySheet_(ss);
  const rNum = Number(req.rowNumber);
  const lastRow = sheet ? sheet.getLastRow() : 0;
  if (!sheet || rNum < 2 || rNum > lastRow) {
    throw makeError_(404, "Baris Capacity Planning tidak ditemukan.");
  }
  const numCols = Math.max(13, sheet.getLastColumn());
  const values = sheet
    .getRange(1, 1, Math.min(lastRow, 10), numCols)
    .getValues();
  const layout = detectCapacityLayout_(values);
  if (rNum <= layout.dataStartIdx) {
    throw makeError_(400, "Baris header tidak dapat dihapus.");
  }
  const leftCols = getCapacityMergeCols_(layout.cols);
  const dataRowCount = Math.max(0, lastRow - layout.dataStartIdx);
  const mergeInfo = inspectCapacityBlockMerges_(
    sheet,
    layout.dataStartIdx + 1,
    dataRowCount,
    leftCols,
  );
  const endRow = Math.min(
    lastRow,
    Math.max(
      rNum,
      Number(req.blockEndRow || 0),
      mergeInfo.spanByStartRow[rNum] || rNum,
    ),
  );
  const delCount = Math.max(1, endRow - rNum + 1);

  const rowVals = sheet.getRange(rNum, 1, 1, numCols).getValues()[0];
  const appText =
    layout.cols.aplikasi !== -1 ? rowVals[layout.cols.aplikasi] : "";
  const summary = String(
    (appText || "") + " R" + rNum + (delCount > 1 ? "-R" + endRow : ""),
  ).trim();

  if (delCount > 1) {
    leftCols.forEach((c0) => {
      try {
        const mr = sheet.getRange(rNum, c0 + 1, delCount, 1);
        if (typeof mr.breakApart === "function") mr.breakApart();
      } catch (e) {}
    });
    sheet.deleteRows(rNum, delCount);
  } else {
    safeDeleteRow_(sheet, rNum);
  }

  writeAudit_(
    session.username,
    "DELETE_CAPACITY",
    sheet.getName(),
    "R" + rNum,
    summary.slice(0, 80),
  );
  return { ok: true };
}

// ============================================================================
// MODUL 11: HANDOVER OTI ("Handover Terstruktur")
// Format 11 Kolom Sheet Asli (Aplikasi dapat ter-merge vertikal per aplikasi):
// A: Aplikasi | B: Dokumen Handover Aplikasi | C: Nama Dokumen | D: UIC |
// E: ISP-PPO (Sudah/belum) | F: Tgl Diserahkan | G: APP/SVM (Sudah/belum) |
// H: Tgl Diterima | I: Keterangan | J: W4 Maret | K: progress 7 April
// ============================================================================

const HANDOVER_DEFAULT_HEADERS = [
  "Aplikasi",
  "Dokumen Handover Aplikasi",
  "Nama Dokumen",
  "UIC",
  "ISP-PPO (Sudah/belum)",
  "Tgl Diserahkan",
  "APP/SVM (Sudah/belum)",
  "Tgl Diterima",
  "Keterangan",
  "W4 Maret",
  "progress 7 April",
];

function findHandoverSheet_(ss, sheetMap) {
  const aliases = CONFIG.HANDOVER_SHEET_ALIASES || [CONFIG.SHEET_HANDOVER];
  for (let i = 0; i < aliases.length; i++) {
    const hit = findSheetByNameFlexible_(ss, aliases[i], sheetMap);
    if (hit) return hit;
  }
  const sheets = ss.getSheets();
  for (let i = 0; i < sheets.length; i++) {
    const low = sheets[i].getName().trim().toLowerCase();
    if (
      low.indexOf("handover") !== -1 ||
      (low.indexOf("oti") !== -1 && low.indexOf("ofi") === -1)
    ) {
      return sheets[i];
    }
  }
  return null;
}

function getOrCreateHandoverSheet_(ss) {
  let sheet = findHandoverSheet_(ss);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_HANDOVER);
    sheet.appendRow(HANDOVER_DEFAULT_HEADERS);
  }
  return sheet;
}

function detectHandoverLayout_(values) {
  let headerIdx = -1;
  const maxScan = Math.min(values.length - 1, 8);
  for (let r = 0; r <= maxScan; r++) {
    const low = (values[r] || []).map(normHeaderKey_);
    const hasDoc = low.some(
      (x) =>
        x.indexOf("nama dokumen") !== -1 ||
        x.indexOf("dokumen handover") !== -1,
    );
    const hasCheck = low.some(
      (x) =>
        x.indexOf("isp-ppo") !== -1 ||
        x.indexOf("app/svm") !== -1 ||
        x === "uic",
    );
    if (hasDoc && hasCheck) {
      headerIdx = r;
      break;
    }
  }
  if (headerIdx === -1) headerIdx = 0;

  const hRow = (values[headerIdx] || []).map(normHeaderKey_);
  const findHeader = (needles) => {
    for (let c = 0; c < hRow.length; c++) {
      const h = hRow[c];
      for (let k = 0; k < needles.length; k++) {
        if (h === needles[k] || h.indexOf(needles[k]) !== -1) return c;
      }
    }
    return -1;
  };

  const colApp = findHeader(["aplikasi", "sistem", "application"]);
  const baseOff = colApp !== -1 ? colApp : 0;
  const findOrDef = (needles, offset) => {
    const hit = findHeader(needles);
    return hit !== -1 ? hit : baseOff + offset;
  };

  return {
    headerIdx: headerIdx,
    dataStartIdx: headerIdx + 1,
    cols: {
      aplikasi: colApp !== -1 ? colApp : 0,
      jalur: findOrDef(["dokumen handover"], 1),
      namaDokumen: findOrDef(["nama dokumen", "dokumen"], 2),
      uic: findOrDef(["uic"], 3),
      ispPpo: findOrDef(["isp-ppo", "isp ppo"], 4),
      tglDiserahkan: findOrDef(["tgl diserahkan", "tanggal diserahkan"], 5),
      appSvm: findOrDef(["app/svm", "app svm"], 6),
      tglDiterima: findOrDef(["tgl diterima", "tanggal diterima"], 7),
      keterangan: findOrDef(["keterangan", "ket"], 8),
      w4Maret: findOrDef(["w4 maret"], 9),
      progress7April: findOrDef(
        ["progress 7 april", "progres 7 april", "7 april"],
        10,
      ),
    },
  };
}

function normalizeHandoverCheck_(val) {
  const s = String(val || "").trim();
  if (!s) return "";
  const low = s.toLowerCase();
  if (
    low === "sudah" ||
    low === "yes" ||
    low === "done" ||
    low === "ok" ||
    low === "v" ||
    low === "✓" ||
    low === "true"
  ) {
    return "Sudah";
  }
  if (
    low === "belum" ||
    low === "no" ||
    low === "not yet" ||
    low === "pending" ||
    low === "false"
  ) {
    return "Belum";
  }
  return s;
}

function readHandoverSheet_(sheet) {
  if (!sheet) return { exists: false, items: [], apps: [], jalurs: [] };
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return { exists: true, items: [], apps: [], jalurs: [] };

  const numCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(11, sheet.getLastColumn()),
  );
  const range = sheet.getRange(1, 1, lastRow, numCols);
  const values = range.getValues();
  const dispValues =
    typeof range.getDisplayValues === "function"
      ? range.getDisplayValues()
      : values;
  const layout = detectHandoverLayout_(values);
  const cols = layout.cols;

  const dataRowCount = Math.max(0, lastRow - layout.dataStartIdx);
  const mergeInfo = inspectCapacityBlockMerges_(
    sheet,
    layout.dataStartIdx + 1,
    dataRowCount,
    [cols.aplikasi],
  );

  const items = [];
  const appSeen = Object.create(null);
  const apps = [];
  const jalurSeen = Object.create(null);
  const jalurs = [];
  let lastApp = "";

  for (let i = layout.dataStartIdx; i < values.length; i++) {
    const r = values[i];
    const dr = dispValues[i] || r;
    const rowNum = i + 1;
    const cellText = (idx) => {
      if (idx < 0 || idx >= r.length) return "";
      const dv = String(
        dr[idx] !== undefined && dr[idx] !== null ? dr[idx] : "",
      ).trim();
      if (dv !== "") return dv;
      return String(
        r[idx] !== undefined && r[idx] !== null ? r[idx] : "",
      ).trim();
    };

    const rawApp = cellText(cols.aplikasi);
    const jalur = cellText(cols.jalur);
    const namaDok = cellText(cols.namaDokumen);
    const uic = cellText(cols.uic);
    const ispPpo = normalizeHandoverCheck_(cellText(cols.ispPpo));
    const tglDiserahkan = formatRefDateCell_(r[cols.tglDiserahkan]);
    const appSvm = normalizeHandoverCheck_(cellText(cols.appSvm));
    const tglDiterima = formatRefDateCell_(r[cols.tglDiterima]);
    const ket = cellText(cols.keterangan);
    const w4Maret = cellText(cols.w4Maret);
    const progress7April = cellText(cols.progress7April);

    const hasDocData = !!(
      jalur ||
      namaDok ||
      uic ||
      ispPpo ||
      tglDiserahkan ||
      appSvm ||
      tglDiterima ||
      ket ||
      w4Maret ||
      progress7April
    );
    if (!rawApp && !hasDocData) {
      lastApp = "";
      continue;
    }

    const appName = rawApp || lastApp || "";
    if (rawApp) lastApp = rawApp;
    if (appName && !appSeen[appName.toLowerCase()]) {
      appSeen[appName.toLowerCase()] = true;
      apps.push(appName);
    }
    if (jalur && !jalurSeen[jalur.toLowerCase()]) {
      jalurSeen[jalur.toLowerCase()] = true;
      jalurs.push(jalur);
    }

    const mergeOwner = mergeInfo.ownerStartByRow[rowNum] || rowNum;
    const mergeSpanEnd = mergeInfo.spanByStartRow[mergeOwner] || rowNum;

    items.push({
      rowNumber: rowNum,
      no: items.length + 1,
      appMergeStart: mergeOwner,
      appMergeEnd: mergeSpanEnd,
      aplikasi: appName,
      dokumen_handover: jalur,
      nama_dokumen: namaDok,
      uic: uic,
      isp_ppo: ispPpo,
      tgl_diserahkan: tglDiserahkan,
      app_svm: appSvm,
      tgl_diterima: tglDiterima,
      keterangan: ket,
      w4_maret: w4Maret,
      progress_7_april: progress7April,
    });
  }

  return { exists: true, items: items, apps: apps, jalurs: jalurs };
}

function handleGetHandover_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const sheet = findHandoverSheet_(ss, sheetMap);
  const res = readHandoverSheet_(sheet);
  return {
    ok: true,
    exists: res.exists,
    sheetName: sheet ? sheet.getName() : CONFIG.SHEET_HANDOVER,
    apps: res.apps,
    jalurs: res.jalurs,
    items: res.items,
  };
}

function getCellMergeBounds_(cell) {
  if (
    !cell ||
    typeof cell.isPartOfMerge !== "function" ||
    !cell.isPartOfMerge()
  ) {
    return null;
  }
  const merged = cell.getMergedRanges();
  if (!merged || !merged.length) return null;
  return {
    range: merged[0],
    startRow: merged[0].getRow(),
    endRow: merged[0].getLastRow(),
    col: merged[0].getColumn(),
  };
}

function handleSaveHandover_(req, session) {
  const d = req.data || {};
  const appName = String(d.aplikasi || "").trim();
  const jalur = String(d.dokumen_handover || "").trim();
  const namaDok = String(d.nama_dokumen || "").trim();
  if (!appName || !namaDok) {
    throw makeError_(400, "Aplikasi dan Nama Dokumen wajib diisi.");
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = getOrCreateHandoverSheet_(ss);
  const lastRow = sheet.getLastRow();
  const numCols = Math.max(11, sheet.getLastColumn());
  const values =
    lastRow >= 1 ? sheet.getRange(1, 1, lastRow, numCols).getValues() : [];
  const layout = detectHandoverLayout_(values);
  const cols = layout.cols;

  const ispVal = normalizeHandoverCheck_(d.isp_ppo);
  const appSvmVal = normalizeHandoverCheck_(d.app_svm);
  const tglDisVal = d.tgl_diserahkan
    ? parseDateForSheet_(d.tgl_diserahkan)
    : "";
  const tglDitVal = d.tgl_diterima ? parseDateForSheet_(d.tgl_diterima) : "";

  const rNum = Number(d.rowNumber);
  const isEdit = rNum > layout.dataStartIdx && rNum <= lastRow;
  let targetRow = rNum;

  if (!isEdit) {
    const readRes = readHandoverSheet_(sheet);
    const sameAppItems = readRes.items.filter(
      (it) =>
        String(it.aplikasi || "")
          .trim()
          .toLowerCase() === appName.toLowerCase(),
    );
    if (sameAppItems.length > 0) {
      const lastItem = sameAppItems[sameAppItems.length - 1];
      const groupEndRow = Math.max(
        lastItem.rowNumber,
        lastItem.appMergeEnd || lastItem.rowNumber,
      );
      const groupStartRow =
        sameAppItems[0].appMergeStart || sameAppItems[0].rowNumber;
      const appCell = sheet.getRange(groupStartRow, cols.aplikasi + 1);
      const mb = getCellMergeBounds_(appCell);
      if (mb && typeof mb.range.breakApart === "function") {
        mb.range.breakApart();
      }
      sheet.insertRowAfter(groupEndRow);
      targetRow = groupEndRow + 1;
      const mergeSpan = targetRow - groupStartRow + 1;
      writeCellPreservingFormula_(
        sheet,
        groupStartRow,
        cols.aplikasi + 1,
        appName,
      );
      if (mergeSpan > 1) {
        try {
          sheet
            .getRange(groupStartRow, cols.aplikasi + 1, mergeSpan, 1)
            .mergeVertically();
        } catch (e) {}
      }
    } else {
      targetRow =
        findLastFilledRowByCols_(values, layout.dataStartIdx, [
          cols.aplikasi,
          cols.jalur,
          cols.namaDokumen,
          cols.uic,
        ]) + 1;
      const neededCols = Math.max(11, cols.progress7April + 1);
      if (sheet.getMaxColumns() < neededCols) {
        sheet.insertColumnsAfter(
          sheet.getMaxColumns(),
          neededCols - sheet.getMaxColumns(),
        );
      }
      writeCellPreservingFormula_(sheet, targetRow, cols.aplikasi + 1, appName);
    }
  } else {
    const appCell = sheet.getRange(targetRow, cols.aplikasi + 1);
    const mb = getCellMergeBounds_(appCell);
    const currentAppVal = mb
      ? String(
          sheet.getRange(mb.startRow, cols.aplikasi + 1).getValue() || "",
        ).trim()
      : String(appCell.getValue() || "").trim();
    if (!mb || mb.startRow === mb.endRow) {
      writeCellPreservingFormula_(sheet, targetRow, cols.aplikasi + 1, appName);
    } else if (currentAppVal.toLowerCase() !== appName.toLowerCase()) {
      const span = mb.endRow - mb.startRow + 1;
      mb.range.breakApart();
      if (targetRow === mb.startRow && span > 1) {
        writeCellPreservingFormula_(
          sheet,
          mb.startRow + 1,
          cols.aplikasi + 1,
          currentAppVal,
        );
        if (span - 1 > 1) {
          try {
            sheet
              .getRange(mb.startRow + 1, cols.aplikasi + 1, span - 1, 1)
              .mergeVertically();
          } catch (e) {}
        }
      } else if (targetRow === mb.endRow && span - 1 > 1) {
        try {
          sheet
            .getRange(mb.startRow, cols.aplikasi + 1, span - 1, 1)
            .mergeVertically();
        } catch (e) {}
      }
      writeCellPreservingFormula_(sheet, targetRow, cols.aplikasi + 1, appName);
    }
  }

  writeCellPreservingFormula_(sheet, targetRow, cols.jalur + 1, jalur);
  writeCellPreservingFormula_(sheet, targetRow, cols.namaDokumen + 1, namaDok);
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.uic + 1,
    String(d.uic || "").trim(),
  );
  writeCellPreservingFormula_(sheet, targetRow, cols.ispPpo + 1, ispVal);
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.tglDiserahkan + 1,
    tglDisVal,
  );
  writeCellPreservingFormula_(sheet, targetRow, cols.appSvm + 1, appSvmVal);
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.tglDiterima + 1,
    tglDitVal,
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.keterangan + 1,
    String(d.keterangan || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.w4Maret + 1,
    String(d.w4_maret || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.progress7April + 1,
    String(d.progress_7_april || "").trim(),
  );

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_HANDOVER" : "CREATE_HANDOVER",
    sheet.getName(),
    "R" + targetRow,
    appName + " · " + namaDok.slice(0, 60),
  );
  return { ok: true, rowNumber: targetRow, sheetName: sheet.getName() };
}

function handleToggleHandoverStatus_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findHandoverSheet_(ss);
  const rNum = Number(req.rowNumber);
  const field = String(req.field || "").trim();
  const nextVal = normalizeHandoverCheck_(req.value);
  if (!sheet || rNum < 2 || rNum > sheet.getLastRow()) {
    throw makeError_(404, "Baris Handover OTI tidak ditemukan.");
  }
  const numCols = Math.max(11, sheet.getLastColumn());
  const values = sheet
    .getRange(1, 1, Math.min(sheet.getLastRow(), 10), numCols)
    .getValues();
  const layout = detectHandoverLayout_(values);
  if (rNum <= layout.dataStartIdx) {
    throw makeError_(400, "Baris header tidak dapat diubah.");
  }

  let statusCol = -1;
  let dateCol = -1;
  if (field === "isp_ppo") {
    statusCol = layout.cols.ispPpo;
    dateCol = layout.cols.tglDiserahkan;
  } else if (field === "app_svm") {
    statusCol = layout.cols.appSvm;
    dateCol = layout.cols.tglDiterima;
  } else {
    throw makeError_(400, "Field toggle handover tidak valid: " + field);
  }

  writeCellPreservingFormula_(sheet, rNum, statusCol + 1, nextVal);
  if (nextVal === "Sudah") {
    const curDate = sheet.getRange(rNum, dateCol + 1).getValue();
    if (!curDate) {
      const dateStr = req.tanggal
        ? String(req.tanggal)
        : formatWibDate_(new Date(), false);
      writeCellPreservingFormula_(
        sheet,
        rNum,
        dateCol + 1,
        parseDateForSheet_(dateStr),
      );
    }
  } else if (nextVal === "Belum" || nextVal === "") {
    writeCellPreservingFormula_(sheet, rNum, dateCol + 1, "");
  }

  const docTitle = String(
    sheet.getRange(rNum, layout.cols.namaDokumen + 1).getValue() || "R" + rNum,
  );
  writeAudit_(
    session.username,
    "TOGGLE_HANDOVER",
    sheet.getName(),
    "R" + rNum,
    field + " -> " + (nextVal || "-") + " (" + docTitle.slice(0, 50) + ")",
  );
  return { ok: true, rowNumber: rNum, value: nextVal };
}

function handleDeleteHandover_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findHandoverSheet_(ss);
  const rNum = Number(req.rowNumber);
  const lastRow = sheet ? sheet.getLastRow() : 0;
  if (!sheet || rNum < 2 || rNum > lastRow) {
    throw makeError_(404, "Baris Handover OTI tidak ditemukan.");
  }
  const numCols = Math.max(11, sheet.getLastColumn());
  const values = sheet
    .getRange(1, 1, Math.min(lastRow, 10), numCols)
    .getValues();
  const layout = detectHandoverLayout_(values);
  if (rNum <= layout.dataStartIdx) {
    throw makeError_(400, "Baris header tidak dapat dihapus.");
  }

  const docTitle = String(
    sheet.getRange(rNum, layout.cols.namaDokumen + 1).getValue() || "R" + rNum,
  );
  const appCell = sheet.getRange(rNum, layout.cols.aplikasi + 1);
  const mb = getCellMergeBounds_(appCell);
  if (mb && mb.endRow > mb.startRow) {
    const span = mb.endRow - mb.startRow + 1;
    const anchorVal = sheet
      .getRange(mb.startRow, layout.cols.aplikasi + 1)
      .getValue();
    mb.range.breakApart();
    safeDeleteRow_(sheet, rNum);
    const newSpan = span - 1;
    if (rNum === mb.startRow) {
      zzzs;
      sheet.getRange(mb.startRow, layout.cols.aplikasi + 1).setValue(anchorVal);
    }
    if (newSpan > 1) {
      try {
        sheet
          .getRange(mb.startRow, layout.cols.aplikasi + 1, newSpan, 1)
          .mergeVertically();
      } catch (e) {}
    }
  } else {
    safeDeleteRow_(sheet, rNum);
  }

  writeAudit_(
    session.username,
    "DELETE_HANDOVER",
    sheet.getName(),
    "R" + rNum,
    docTitle.slice(0, 80),
  );
  return { ok: true };
}
// ============================================================================
// MODUL 12: OFI LOG ("OFI")
// Format 9 Kolom Sheet Asli:
// A: No | B: Tanggal (mm-dd-yyyy) | C: Opportunity For Improvement |
// D: Gap | E: Improvement | F: Tujuan | G: PIC | H: Status | I: Keterangan
// ============================================================================

const OFI_DEFAULT_HEADERS = [
  "No",
  "Tanggal\n(mm-dd-yyyy)",
  "Opportunity For Improvement",
  "Gap",
  "Improvement",
  "Tujuan",
  "PIC",
  "Status",
  "Keterangan",
];

function findOfiSheet_(ss, sheetMap) {
  const aliases = CONFIG.OFI_SHEET_ALIASES || [CONFIG.SHEET_OFI];
  for (let i = 0; i < aliases.length; i++) {
    const hit = findSheetByNameFlexible_(ss, aliases[i], sheetMap);
    if (hit) return hit;
  }
  const sheets = ss.getSheets();
  for (let i = 0; i < sheets.length; i++) {
    const low = sheets[i].getName().trim().toLowerCase();
    if (
      low === "ofi" ||
      low.indexOf("ofi") !== -1 ||
      low.indexOf("opportunity for improvement") !== -1
    ) {
      return sheets[i];
    }
  }
  return null;
}

function getOrCreateOfiSheet_(ss) {
  let sheet = findOfiSheet_(ss);
  if (!sheet) {
    sheet = ss.insertSheet(CONFIG.SHEET_OFI);
    sheet.appendRow(OFI_DEFAULT_HEADERS);
  }
  return sheet;
}

function detectOfiLayout_(values) {
  let headerIdx = -1;
  const maxScan = Math.min(values.length - 1, 8);
  for (let r = 0; r <= maxScan; r++) {
    const low = (values[r] || []).map(normHeaderKey_);
    const hasOfi = low.some(
      (x) =>
        x.indexOf("opportunity") !== -1 || x === "gap" || x === "improvement",
    );
    const hasMeta = low.some(
      (x) => x === "pic" || x === "status" || x === "tujuan",
    );
    if (hasOfi && hasMeta) {
      headerIdx = r;
      break;
    }
  }
  if (headerIdx === -1) headerIdx = 0;

  const hRow = (values[headerIdx] || []).map(normHeaderKey_);
  const findCol = (needles, defIdx, excludeNeedle) => {
    // Pass 1: exact match dulu agar "improvement" tidak ketabrak "opportunity for improvement"
    for (let c = 0; c < hRow.length; c++) {
      const h = hRow[c];
      for (let k = 0; k < needles.length; k++) {
        if (h === needles[k]) return c;
      }
    }
    // Pass 2: fallback substring match
    for (let c = 0; c < hRow.length; c++) {
      const h = hRow[c];
      if (excludeNeedle && h.indexOf(excludeNeedle) !== -1) continue;
      for (let k = 0; k < needles.length; k++) {
        if (h.indexOf(needles[k]) !== -1) return c;
      }
    }
    return defIdx;
  };

  return {
    headerIdx: headerIdx,
    dataStartIdx: headerIdx + 1,
    cols: {
      no: findCol(["no", "no."], 0),
      tanggal: findCol(["tanggal", "tgl", "date"], 1),
      ofi: findCol(["opportunity for improvement", "opportunity", "ofi"], 2),
      gap: findCol(["gap"], 3),
      improvement: findCol(
        ["improvement", "rencana perbaikan"],
        4,
        "opportunity",
      ),
      tujuan: findCol(["tujuan", "objective"], 5),
      pic: findCol(["pic", "uic"], 6),
      status: findCol(["status"], 7),
      keterangan: findCol(["keterangan", "ket"], 8),
    },
  };
}

function normalizeOfiStatus_(val) {
  const s = String(val || "").trim();
  if (!s) return "Open";
  const low = s.toLowerCase();
  if (low === "closed" || low === "done" || low === "selesai") return "Closed";
  if (
    low === "in progress" ||
    low === "on progress" ||
    low === "ongoing" ||
    low === "proses"
  )
    return "In Progress";
  if (low === "open" || low === "baru" || low === "not yet") return "Open";
  return s;
}

function readOfiSheet_(sheet) {
  if (!sheet) return { exists: false, items: [], pics: [], statuses: [] };
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return { exists: true, items: [], pics: [], statuses: [] };

  const numCols = Math.min(
    sheet.getMaxColumns(),
    Math.max(9, sheet.getLastColumn()),
  );
  const range = sheet.getRange(1, 1, lastRow, numCols);
  const values = range.getValues();
  const dispValues =
    typeof range.getDisplayValues === "function"
      ? range.getDisplayValues()
      : values;
  const layout = detectOfiLayout_(values);
  const cols = layout.cols;

  const items = [];
  const picSet = Object.create(null);
  const statusSet = Object.create(null);

  for (let i = layout.dataStartIdx; i < values.length; i++) {
    const r = values[i];
    const dr = dispValues[i] || r;
    const cellText = (idx) => {
      if (idx < 0 || idx >= r.length) return "";
      const dv = String(
        dr[idx] !== undefined && dr[idx] !== null ? dr[idx] : "",
      ).trim();
      if (dv !== "") return dv;
      return String(
        r[idx] !== undefined && r[idx] !== null ? r[idx] : "",
      ).trim();
    };

    const tgl = formatRefDateCell_(r[cols.tanggal]);
    const ofiText = cellText(cols.ofi);
    const gapText = cellText(cols.gap);
    const impText = cellText(cols.improvement);
    const tujuanText = cellText(cols.tujuan);
    const picText = cellText(cols.pic);
    const statusText = normalizeOfiStatus_(cellText(cols.status));
    const ketText = cellText(cols.keterangan);

    if (!tgl && !ofiText && !gapText && !impText) continue;

    if (picText) picSet[picText] = true;
    if (statusText) statusSet[statusText] = true;

    items.push({
      rowNumber: i + 1,
      no:
        r[cols.no] === "" || r[cols.no] === undefined
          ? items.length + 1
          : r[cols.no],
      tanggal: tgl,
      opportunity_for_improvement: ofiText,
      gap: gapText,
      improvement: impText,
      tujuan: tujuanText,
      pic: picText,
      status: statusText,
      keterangan: ketText,
    });
  }

  items.reverse();
  return {
    exists: true,
    items: items,
    pics: Object.keys(picSet).sort(),
    statuses: Object.keys(statusSet).sort(),
  };
}

function handleGetOfi_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheetMap = buildSheetMap_(ss);
  const sheet = findOfiSheet_(ss, sheetMap);
  const res = readOfiSheet_(sheet);
  return {
    ok: true,
    exists: res.exists,
    sheetName: sheet ? sheet.getName() : CONFIG.SHEET_OFI,
    pics: res.pics,
    statuses: res.statuses,
    items: res.items,
  };
}

function handleSaveOfi_(req, session) {
  const d = req.data || {};
  const ofiText = String(d.opportunity_for_improvement || "").trim();
  const gapText = String(d.gap || "").trim();
  const impText = String(d.improvement || "").trim();
  if (!ofiText && !gapText && !impText) {
    throw makeError_(
      400,
      "Minimal isi Opportunity For Improvement, Gap, atau Improvement.",
    );
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = getOrCreateOfiSheet_(ss);
  const lastRow = sheet.getLastRow();
  const numCols = Math.max(9, sheet.getLastColumn());
  const values =
    lastRow >= 1 ? sheet.getRange(1, 1, lastRow, numCols).getValues() : [];
  const layout = detectOfiLayout_(values);
  const cols = layout.cols;

  const rNum = Number(d.rowNumber);
  const isEdit = rNum > layout.dataStartIdx && rNum <= lastRow;
  let targetRow = rNum;

  if (!isEdit) {
    targetRow =
      findLastFilledRowByCols_(values, layout.dataStartIdx, [
        cols.tanggal,
        cols.ofi,
        cols.gap,
        cols.improvement,
      ]) + 1;
    if (sheet.getMaxColumns() < 9) {
      sheet.insertColumnsAfter(
        sheet.getMaxColumns(),
        9 - sheet.getMaxColumns(),
      );
    }
    const prevNo =
      targetRow > layout.dataStartIdx + 1
        ? Number(values[targetRow - 2]?.[cols.no] || 0)
        : 0;
    const seqNo =
      prevNo > 0 ? prevNo + 1 : Math.max(1, targetRow - layout.dataStartIdx);
    writeCellPreservingFormula_(sheet, targetRow, cols.no + 1, seqNo);
  }

  const tglVal = d.tanggal
    ? parseDateForSheet_(d.tanggal)
    : parseDateForSheet_(formatWibDate_(new Date(), false));
  const statusVal = normalizeOfiStatus_(d.status);

  writeCellPreservingFormula_(sheet, targetRow, cols.tanggal + 1, tglVal);
  writeCellPreservingFormula_(sheet, targetRow, cols.ofi + 1, ofiText);
  writeCellPreservingFormula_(sheet, targetRow, cols.gap + 1, gapText);
  writeCellPreservingFormula_(sheet, targetRow, cols.improvement + 1, impText);
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.tujuan + 1,
    String(d.tujuan || "").trim(),
  );
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.pic + 1,
    String(d.pic || session.nama_lengkap || "").trim(),
  );
  writeCellPreservingFormula_(sheet, targetRow, cols.status + 1, statusVal);
  writeCellPreservingFormula_(
    sheet,
    targetRow,
    cols.keterangan + 1,
    String(d.keterangan || "").trim(),
  );

  writeAudit_(
    session.username,
    isEdit ? "UPDATE_OFI" : "CREATE_OFI",
    sheet.getName(),
    "R" + targetRow,
    (ofiText || impText).slice(0, 80) + " -> " + statusVal,
  );
  return { ok: true, rowNumber: targetRow, sheetName: sheet.getName() };
}

function handleToggleOfiStatus_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findOfiSheet_(ss);
  const rNum = Number(req.rowNumber);
  if (!sheet || rNum < 2 || rNum > sheet.getLastRow()) {
    throw makeError_(404, "Baris OFI tidak ditemukan.");
  }
  const numCols = Math.max(9, sheet.getLastColumn());
  const values = sheet
    .getRange(1, 1, Math.min(sheet.getLastRow(), 10), numCols)
    .getValues();
  const layout = detectOfiLayout_(values);
  if (rNum <= layout.dataStartIdx) {
    throw makeError_(400, "Baris header tidak dapat diubah.");
  }

  const nextStatus = normalizeOfiStatus_(req.status);
  writeCellPreservingFormula_(sheet, rNum, layout.cols.status + 1, nextStatus);

  const title = String(
    sheet.getRange(rNum, layout.cols.ofi + 1).getValue() || "R" + rNum,
  );
  writeAudit_(
    session.username,
    "TOGGLE_OFI_STATUS",
    sheet.getName(),
    "R" + rNum,
    title.slice(0, 60) + " -> " + nextStatus,
  );
  return { ok: true, rowNumber: rNum, status: nextStatus };
}

function handleDeleteOfi_(req, session) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = findOfiSheet_(ss);
  const rNum = Number(req.rowNumber);
  const lastRow = sheet ? sheet.getLastRow() : 0;
  if (!sheet || rNum < 2 || rNum > lastRow) {
    throw makeError_(404, "Baris OFI tidak ditemukan.");
  }
  const numCols = Math.max(9, sheet.getLastColumn());
  const values = sheet
    .getRange(1, 1, Math.min(lastRow, 10), numCols)
    .getValues();
  const layout = detectOfiLayout_(values);
  if (rNum <= layout.dataStartIdx) {
    throw makeError_(400, "Baris header tidak dapat dihapus.");
  }
  const summary = String(
    sheet.getRange(rNum, layout.cols.ofi + 1).getValue() || "R" + rNum,
  );
  safeDeleteRow_(sheet, rNum);
  writeAudit_(
    session.username,
    "DELETE_OFI",
    sheet.getName(),
    "R" + rNum,
    summary.slice(0, 80),
  );
  return { ok: true };
}

// ============================================================================
// UTILITIES
// ============================================================================

function verifyToken_(token) {
  if (!token) return null;
  const raw = CacheService.getScriptCache().get("SESSION_" + token);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch (e) {
    return null;
  }
}

function requireRole_(session, allowedRoles) {
  if (allowedRoles.indexOf(session.role) === -1) {
    throw makeError_(
      403,
      "Akses ditolak. Role Anda (" +
        session.role +
        ") tidak memiliki izin aksi ini.",
    );
  }
}

function withLock_(fn) {
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    return fn();
  } finally {
    lock.releaseLock();
  }
}

function getScriptSecret_(key) {
  const val = PropertiesService.getScriptProperties().getProperty(key);
  if (!val) {
    throw makeError_(
      500,
      "Script Property '" +
        key +
        "' belum diisi di Apps Script -> Project Settings.",
    );
  }
  return val;
}

function hashPassword_(plain) {
  const bytes = Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256,
    plain + getScriptSecret_("AUTH_SALT"),
    Utilities.Charset.UTF_8,
  );
  return bytes
    .map((b) => ("0" + (b < 0 ? b + 256 : b).toString(16)).slice(-2))
    .join("");
}

function writeAudit_(username, action, targetSheet, recordId, summary) {
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const sheet = ss.getSheetByName(CONFIG.SHEET_AUDIT);
    if (!sheet) return;
    sheet.appendRow([
      "LOG-" + Date.now(),
      nowIso_(),
      username,
      action,
      targetSheet,
      recordId,
      summary,
    ]);
  } catch (e) {
    // Jangan gagalkan request utama jika audit gagal tulis
  }
}

const WIB_OFFSET_MS = 7 * 3600 * 1000;
let cachedSheetTz_ = "";
let cachedSheetDateFmt_;

function getSheetTimeZone_() {
  if (!cachedSheetTz_) {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    cachedSheetTz_ =
      (ss &&
        typeof ss.getSpreadsheetTimeZone === "function" &&
        ss.getSpreadsheetTimeZone()) ||
      "Asia/Jakarta";
  }
  return cachedSheetTz_;
}

function pad2_(n) {
  return n < 10 ? "0" + n : String(n);
}

function formatWibDate_(val, includeTime) {
  const t = val.getTime();
  if (isNaN(t)) return "";
  if (t < 0) {
    return Utilities.formatDate(
      val,
      "Asia/Jakarta",
      includeTime ? "yyyy-MM-dd HH:mm:ss" : "yyyy-MM-dd",
    );
  }
  const d = new Date(t + WIB_OFFSET_MS);
  const datePart =
    d.getUTCFullYear() +
    "-" +
    pad2_(d.getUTCMonth() + 1) +
    "-" +
    pad2_(d.getUTCDate());
  if (!includeTime) return datePart;
  return (
    datePart +
    " " +
    pad2_(d.getUTCHours()) +
    ":" +
    pad2_(d.getUTCMinutes()) +
    ":" +
    pad2_(d.getUTCSeconds())
  );
}

function nowIso_() {
  return formatWibDate_(new Date(), true);
}

function formatDateOnly_(val) {
  if (!val) return "";
  if (val instanceof Date) {
    const t = val.getTime();
    if (isNaN(t)) return "";
    const tz = getSheetTimeZone_();
    if (tz === "Asia/Jakarta") {
      return formatWibDate_(val, false);
    }
    if (t < 0) {
      return Utilities.formatDate(val, tz, "yyyy-MM-dd");
    }
    if (cachedSheetDateFmt_ === undefined) {
      try {
        cachedSheetDateFmt_ = new Intl.DateTimeFormat("en-CA", {
          timeZone: tz,
          year: "numeric",
          month: "2-digit",
          day: "2-digit",
        });
      } catch (e) {
        cachedSheetDateFmt_ = null;
      }
    }
    return cachedSheetDateFmt_
      ? cachedSheetDateFmt_.format(val)
      : Utilities.formatDate(val, tz, "yyyy-MM-dd");
  }
  return String(val).slice(0, 10);
}

function parseDateForSheet_(val) {
  const s = String(val || "").trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return val || "";
  return Utilities.parseDate(
    s + " 00:00:00",
    getSheetTimeZone_(),
    "yyyy-MM-dd HH:mm:ss",
  );
}

function formatDateCell_(val) {
  if (!val) return "";
  if (val instanceof Date) {
    return formatWibDate_(val, true);
  }
  return String(val);
}

function parseNum_(val) {
  const n = Number(val);
  return isNaN(n) ? 0 : n;
}

function makeError_(statusCode, message) {
  const err = new Error(message);
  err.statusCode = statusCode;
  return err;
}

function jsonResponse_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(
    ContentService.MimeType.JSON,
  );
}
