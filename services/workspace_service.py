"""Google Sheets workspace data and SQLite authentication and audit helpers."""

import asyncio
import httpx
import math
import re
from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException

from core.cache import cache
from core.config import get_settings
from core.security import SESSION_MAX_AGE
from services import account_store
from services.account_migration import import_gas_audit
from services.gas_client import _call_gas, post_gas_action


# Rekap baseline aktivitas/promosi dari workbook tahunan sebelum entri sesi berjalan

WORKSPACE_YEAR_OPTIONS = ["2026", "2025", "2024", "2023", "Semua"]
WORKSPACE_ACTIVITY_TYPES = ["Promosi CR", "Promosi MR", "Promosi IR", "Aktifitas"]
ANNUAL_RECAP_SHEETS = ["Semua", "Project", "MR", "SR", "IR", "Join 2023"]
ANNUAL_RECAP_STATUSES = ["Done", "Done Repromote", "PIR", "Repromote", "Fallback", "In Progress"]
ACTIVITY_MONTH_OPTIONS = [
    "Semua",
    "Desember",
    "November",
    "Oktober",
    "September",
    "Agustus",
    "Juli",
    "Juni",
    "Mei",
    "April",
    "Maret",
    "Februari",
    "Januari",
]
ACTIVITY_TYPE_FILTERS = ["Semua", "Promosi CR", "Promosi MR", "Promosi IR", "Promosi SR", "Aktifitas"]

_DAYS_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
_MONTHS_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]
_SHORT_MONTHS_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def get_today_id_label() -> tuple[str, str]:
    """Return formatted Indonesian day+date string and ISO date for today."""
    now = datetime.now()
    return f"{_DAYS_ID[now.weekday()]}, {now.day} {_MONTHS_ID[now.month - 1]} {now.year}", now.strftime("%Y-%m-%d")

WORKSPACE_SYSTEM_OPTIONS = [
    "BNIdirect Cash",
    "BNIdirect Bisnis",
    "Ekosistem BNIdirect",
    "BNI Xpora",
    "GB Online",
    "CXO & Dashboard",
]


_TODO_UI_TO_SHEET: dict[str, str] = {
    "General (To Do)": "To Do",
    "BNI Direct Cash": "To Do BNI Direct Cash",
    "BNI Direct Bisnis": "To Do BNI Direct Bisnis",
    "CXO": "To Do CXO",
    "TB": "To Do TB",
    "App Lain": "To Do SWMP - App lain",
}
_TODO_SHEET_TO_UI: dict[str, str] = {v.lower(): k for k, v in _TODO_UI_TO_SHEET.items()}
_TODO_SHEET_TO_UI["to do app lain"] = "App Lain"
WORKSPACE_TODO_CATEGORIES = list(_TODO_UI_TO_SHEET)
TODO_CATEGORY_TABS = ["Semua"] + WORKSPACE_TODO_CATEGORIES
TODO_STATUS_OPTIONS = ["In Progress", "Done", "Cancel"]
TODO_STATUS_FILTER_OPTIONS = ["Semua"] + TODO_STATUS_OPTIONS
TODO_SHEET_CHOICES: list[tuple[str, str]] = list(_TODO_UI_TO_SHEET.items())
MEETING_NOTULEN_FILTERS = ["Semua", "Sudah Ada Notulen", "Belum Ada Notulen"]
TICKET_SLA_SECTIONS: list[tuple[str, str]] = [("ticket", "List Ticket"), ("sla", "SLA BNIDirect")]
TICKET_STATUS_OPTIONS = ["In Progress", "Done"]
TICKET_STATUS_FILTERS = ["Semua"] + TICKET_STATUS_OPTIONS
SR_IFM_TABS: list[tuple[str, str]] = [
    ("data", "Data SR IFM"),
    ("assigned", "List SR Assigned"),
    ("closed", "List SR Closed"),
    ("count", "Count per PIC"),
    ("stages", "Tahapan Task"),
    ("raw", "Raw Data IFM"),
]
SR_IFM_STAGE_TABS: list[tuple[str, str]] = [
    ("non_prod", "Non-Prod"),
    ("testing_non_prod", "Pengujian Non-Prod"),
    ("prod", "Production"),
]
SR_IFM_DEDUP_FILTERS = ["Semua", "TRUE", "FALSE"]
SR_IFM_WRITABLE_SHEETS = {"data", "raw"}

REF_SR_JENIS_OPTIONS = ["Deployment", "Non-Deployment"]
REF_SR_STATUS_DOK_OPTIONS = ["Full Signed", "In Progress", "Rejected"]
REF_SR_STATUS_SR_OPTIONS = ["Not Yet", "Ongoing", "Done"]


def _gas_actor(user: Optional[dict[str, Any]]) -> dict[str, str]:
    u = user or {}
    return {
        "user_id": str(u.get("user_id", "")),
        "username": str(u.get("username", "")),
        "nama_lengkap": str(u.get("nama_lengkap", "")),
        "role": str(u.get("role", "Viewer")),
    }


_DOWNTIME_SYSTEM_FIELDS: list[tuple[str, str]] = [
    ("xpora", "Xpora"),
    ("gbonline", "GB Online"),
    ("cxo", "CXO"),
    ("edc", "EDC"),
    ("dashboard_bg", "Dashboard BG"),
    ("bau", "BAU"),
]


def _normalize_downtime_dict(raw_dt: Any, sistem: str = "", fallback_total: int = 0) -> tuple[dict[str, int], int, list[tuple[str, int]]]:
    src = raw_dt if isinstance(raw_dt, dict) else {}
    dt = {k: max(0, int(src.get(k, 0) or 0)) for k, _ in _DOWNTIME_SYSTEM_FIELDS}
    total = sum(dt.values())
    if total == 0 and int(fallback_total or 0) > 0:
        bucket = _system_to_downtime_bucket(sistem)
        dt[bucket] = max(0, int(fallback_total or 0))
        total = dt[bucket]
    parts = [(label, dt[k]) for k, label in _DOWNTIME_SYSTEM_FIELDS if dt[k] > 0]
    return dt, total, parts


def _normalize_codegs_activity_row(
    row: dict[str, Any],
    *,
    sheet_label: str = "",
    fallback_idx: int = 1,
) -> dict[str, Any]:
    raw_sheet = str(sheet_label or row.get("sheetName") or row.get("sheet_label") or "").strip()
    sistem = str(row.get("sistem", "") or "-")
    title = str(row.get("nama_aktifitas", "") or "-")
    cr_ir = str(row.get("no_cr_ir", "-") or "-")
    dt_dict, dt_total, dt_parts = _normalize_downtime_dict(
        row.get("downtime"),
        sistem=sistem,
        fallback_total=int(row.get("downtime_total", row.get("downtime_sec", 0)) or 0),
    )
    uic_val = str(row.get("uic", "") or "-")
    diskripsi_val = str(row.get("diskripsi", row.get("deskripsi", "")) or "-")
    ket_val = str(row.get("keterangan", "") or "-")
    tgl_raw = str(row.get("tanggal", "") or "-")

    return {
        "id": str(row.get("id") or f"{raw_sheet}::{row.get('rowNumber', fallback_idx)}"),
        "row_number": int(row.get("rowNumber") or 0),
        "no": row.get("no", fallback_idx),
        "tahun": int(row.get("tahun") or _extract_year_int(raw_sheet, tgl_raw)),
        "sheet_name": _map_annual_sheet_group(raw_sheet),
        "sheet_label": raw_sheet,
        "bulan_sheet": raw_sheet,
        "jenis": _normalize_activity_type(f"{title} {cr_ir}"),
        "tanggal": tgl_raw,
        "sistem": sistem,
        "nama_aktifitas": title,
        "no_cr_ir": cr_ir,
        "diskripsi": diskripsi_val,
        "uic": uic_val,
        "keterangan": ket_val,
        "status": str(row.get("status", "") or "").strip() or "-",
        "downtime": dt_dict,
        "downtime_total": dt_total,
        "downtime_parts": dt_parts,
    }


def _system_to_downtime_bucket(sistem: str) -> str:
    s = (sistem or "").strip().lower()
    if "xpora" in s:
        return "xpora"
    if "gb" in s or "online" in s:
        return "gbonline"
    if "cxo" in s:
        return "cxo"
    if "dashboard" in s or "bpjs" in s:
        return "dashboard_bg"
    if "edc" in s:
        return "edc"
    return "bau"


def _system_to_downtime_payload(sistem: str, downtime_sec: int) -> dict[str, int]:
    sec = max(0, int(downtime_sec or 0))
    return {_system_to_downtime_bucket(sistem): sec} if sec > 0 else {}


def _format_id_display_date(raw_date: Any) -> str:
    s = str(raw_date or "").strip()
    if not s:
        return "-"
    if len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-":
        try:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
            return f"{dt.day:02d} {_SHORT_MONTHS_ID[dt.month - 1]} {dt.year}"
        except ValueError:
            return s[:10]
    return s


def _extract_year_int(sheet_label: str, raw_date: Any) -> int:
    for token in (sheet_label or "").split():
        if token.isdigit() and len(token) == 4:
            return int(token)
    s = str(raw_date or "").strip()
    if len(s) >= 4 and s[:4].isdigit():
        return int(s[:4])
    for part in s.split():
        if part.isdigit() and len(part) == 4:
            return int(part)
    return datetime.now().year


def _map_annual_sheet_group(raw_sheet_name: str) -> str:
    low = (raw_sheet_name or "").strip().lower()
    if low.startswith("project"):
        return "Project"
    if low.startswith("mr"):
        return "MR"
    if low.startswith("sr"):
        return "SR"
    if low.startswith("ir"):
        return "IR"
    return "Join 2023"


def can_edit_workspace(user: Optional[dict[str, Any]]) -> bool:
    """Return True if the signed-in user can mutate operational records."""
    return bool(user and user.get("role") in {"Admin", "PIC"})


def is_admin(user: Optional[dict[str, Any]]) -> bool:
    """Return True if the signed-in user has Admin privileges."""
    return bool(user and user.get("role") == "Admin")


class WorkspaceDataError(HTTPException):
    def __init__(self):
        super().__init__(status_code=503, detail="Google Sheets belum dapat diakses. Coba Reload Sheet.")

async def _read_workspace(action: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        response = await _call_gas("POST", action, payload)
    except (httpx.HTTPError, ValueError) as exc:
        raise WorkspaceDataError() from exc
    if not response or not response.get("ok"):
        raise WorkspaceDataError()
    return response


async def _write_workspace(action: str, payload: dict[str, Any], *, actor: dict[str, Any]) -> dict[str, Any]:
    try:
        response = await post_gas_action(action, payload, actor=actor)
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Perubahan belum terkonfirmasi oleh Google Sheets. Periksa data sebelum mencoba lagi.") from exc
    finally:
        cache.invalidate("workspace:")
    if not response or not response.get("ok"):
        raise HTTPException(502, "Perubahan tidak terkonfirmasi oleh Google Sheets.")
    return response


async def authenticate_user(username: str, password: str) -> Optional[dict[str, Any]]:
    """Authenticate using SQLite. Existing GAS accounts upgrade at their first login."""
    clean_user = (username or "").strip().lower()
    if not clean_user or not password:
        return None

    account = account_store.find_account(clean_user)
    if not account or account["status"] != "Active":
        return None
    updated_hash = None
    if account["legacy_gas"]:
        try:
            remote = await _call_gas("POST", "login", {
                "username": clean_user, "password": password, "stateless": True,
            })
        except (httpx.HTTPError, ValueError):
            return None
        if not remote or not remote.get("ok"):
            return None
        remote_user = remote.get("user") or {}
        if str(remote_user.get("user_id")) != account["user_id"]:
            return None
        updated_hash = await asyncio.to_thread(account_store.hash_password, password)
    elif not await asyncio.to_thread(account_store.verify_password, password, account["password_hash"]):
        return None

    return account_store.finish_login(account, SESSION_MAX_AGE, updated_hash)


def _format_top_downtime_summary(dt_map: Any) -> str:
    if not isinstance(dt_map, dict):
        return ""
    pairs = [
        (label, int(dt_map.get(key, 0) or 0))
        for key, label in _DOWNTIME_SYSTEM_FIELDS
        if int(dt_map.get(key, 0) or 0) > 0
    ]
    if not pairs:
        return ""
    pairs.sort(key=lambda item: item[1], reverse=True)
    return " · ".join(f"{lbl}: {val}" for lbl, val in pairs[:2])


def _normalize_activity_type(raw_jenis: str) -> str:
    clean = (raw_jenis or "").strip()
    if clean in WORKSPACE_ACTIVITY_TYPES:
        return clean
    if "cr" in clean.lower():
        return "Promosi CR"
    if "mr" in clean.lower():
        return "Promosi MR"
    if "ir" in clean.lower():
        return "Promosi IR"
    return "Aktifitas"


def _build_bar_chart(counts: dict[str, int]) -> dict[str, Any]:
    raw_max = max(counts.values()) if counts else 0
    if raw_max <= 120:
        step = 30
    else:
        step = max(30, ((raw_max + 3) // 4 + 9) // 10 * 10)
    max_tick = step * 4
    ticks_desc = [max_tick, step * 3, step * 2, step, 0]
    peak = max(counts.values()) if counts else 0

    bars = []
    for lbl in WORKSPACE_ACTIVITY_TYPES:
        val = counts.get(lbl, 0)
        pct = round((val / max_tick) * 100, 1) if max_tick > 0 else 0.0
        if val > 0 and pct < 4.0:
            pct = 4.0
        bars.append(
            {
                "label": lbl,
                "count": val,
                "height_pct": min(100.0, pct),
                "is_peak": (val == peak and val > 0),
            }
        )
    return {
        "total": sum(counts.values()),
        "max_tick": max_tick,
        "ticks_desc": ticks_desc,
        "bars": bars,
    }


def _paginate_slice(items: list[Any], page: int, per_page: int = 6) -> tuple[list[Any], int, int]:
    total = len(items)
    total_pages = max(1, (total + per_page - 1) // per_page)
    safe_page = min(max(1, int(page or 1)), total_pages)
    start = (safe_page - 1) * per_page
    return items[start : start + per_page], safe_page, total_pages


def _with_overview_pagination(
    base_data: dict[str, Any],
    *,
    todo_page: int = 1,
    act_page: int = 1,
    per_page: int = 6,
) -> dict[str, Any]:
    out = dict(base_data)
    todos = list(base_data.get("todo_in_progress") or [])
    acts = list(base_data.get("recent_activities") or [])
    todo_items, safe_todo_page, todo_total_pages = _paginate_slice(todos, todo_page, per_page)
    act_items, safe_act_page, act_total_pages = _paginate_slice(acts, act_page, per_page)
    out.update(
        {
            "todo_page_items": todo_items,
            "todo_page": safe_todo_page,
            "todo_total_pages": todo_total_pages,
            "act_page_items": act_items,
            "act_page": safe_act_page,
            "act_total_pages": act_total_pages,
        }
    )
    return out


async def sync_workspace_excel(user: dict[str, Any]) -> dict[str, Any]:
    try:
        return await post_gas_action("syncExcel", {}, actor=user)
    except (httpx.HTTPError, ValueError):
        return {"ok": False, "status": 502}
    finally:
        # Sync yang dilewati juga bisa berarti pengguna lain baru memperbarui data.
        cache.invalidate("workspace:")


async def get_workspace_overview_data(
    year: str = "2026",
    *,
    todo_page: int = 1,
    act_page: int = 1,
) -> dict[str, Any]:
    """Assemble KPI cards, Bar Chart distribution, In-Progress To-Dos, and Recent Activities."""
    clean_year = (year or "2026").strip()
    if clean_year not in WORKSPACE_YEAR_OPTIONS:
        clean_year = "2026"
    target_year = int(clean_year) if clean_year.isdigit() else None

    today_label, today_iso = get_today_id_label()
    period_label = "Semua Tahun (2023–2026)" if target_year is None else f"Tahun {target_year}"

    settings = get_settings()
    if settings.has_gas:
        cache_key = f"workspace:overview:{clean_year}"
        cached = cache.get(cache_key)
        if cached is not None:
            return _with_overview_pagination(cached, todo_page=todo_page, act_page=act_page)
        try:
            remote = await _call_gas("POST", "getDashboard", {"year": clean_year, "activityLimit": 60})
            if remote and remote.get("ok"):
                counts = {k: 0 for k in WORKSPACE_ACTIVITY_TYPES}
                for row in (remote.get("charts") or {}).get("activityByType", []):
                    label = _normalize_activity_type(str(row.get("name", "")))
                    counts[label] = counts.get(label, 0) + int(row.get("value", 0) or 0)

                kpi = remote.get("kpi") or {}
                promo_total = int(
                    kpi.get("totalPromotions", counts["Promosi CR"] + counts["Promosi MR"] + counts["Promosi IR"])
                )
                status_counts = {
                    str(item.get("name", "")).strip().lower(): int(item.get("value", 0) or 0)
                    for item in ((remote.get("charts") or {}).get("statusBreakdown") or [])
                }
                promo_done = int(kpi.get("promosiDone", 0) or 0) or (
                    status_counts.get("done", 0) + status_counts.get("done repromote", 0)
                )
                promo_pir = status_counts.get("pir", 0)
                total_downtime_sec = int(kpi.get("totalDowntimeSec", 0) or 0)
                top_downtime_summary = _format_top_downtime_summary(kpi.get("downtimeByApp"))

                todos = []
                for td in remote.get("activeTodos") or []:
                    sheet_cat = str(td.get("category", "To Do"))
                    todos.append(
                        {
                            "id": str(td.get("id", "")),
                            "kategori": _TODO_SHEET_TO_UI.get(sheet_cat.lower(), sheet_cat),
                            "tahun": int(td.get("year") or datetime.now().year),
                            "judul": str(td.get("nama_aktifitas", "")),
                            "pic": str(td.get("pic", "-") or "-"),
                            "target": _format_id_display_date(td.get("tanggal")),
                            "status": str(td.get("status", "In Progress")),
                            "tanggal_done": _format_id_display_date(td.get("tanggal_done")) if td.get("tanggal_done") else "",
                            "keterangan": str(td.get("keterangan", "") or ""),
                        }
                    )

                recent_acts = [
                    _normalize_codegs_activity_row(act, fallback_idx=idx)
                    for idx, act in enumerate(remote.get("recentActivities") or [], start=1)
                ]

                raw_meet = remote.get("nextMeeting") or {}
                next_meeting = (
                    {
                        "tanggal": _format_id_display_date(raw_meet.get("tanggal")),
                        "waktu": str(raw_meet.get("waktu", "-") or "-"),
                        "nama_aktifitas": str(raw_meet.get("nama_aktifitas", "Belum ada agenda terjadwal") or "Belum ada agenda terjadwal"),
                        "pic": str(raw_meet.get("pic", "-") or "-"),
                    }
                    if raw_meet
                    else {"tanggal": "-", "waktu": "-", "nama_aktifitas": "Belum ada agenda terjadwal", "pic": "-"}
                )

                result = {
                    "today_label": today_label,
                    "today_iso": today_iso,
                    "selected_year": clean_year,
                    "selected_year_label": period_label,
                    "sr_open_count": int(kpi.get("srAssigned", 0) or 0),
                    "sr_last_sync": str(remote.get("srLastSync", "Live · Google Sheets")),
                    "total_downtime_sec": total_downtime_sec,
                    "top_downtime_summary": top_downtime_summary,
                    "promosi_bulan_count": promo_total,
                    "promosi_done_count": promo_done,
                    "promosi_pir_count": promo_pir,
                    "bar_chart": _build_bar_chart(counts),
                    "todo_in_progress": todos,
                    "todo_in_progress_count": len(todos),
                    "recent_activities": recent_acts,
                    "next_meeting": next_meeting,
                    "current_month_label": period_label,
                }
                cache.set(cache_key, result, ttl_seconds=settings.CACHE_TTL_ACTIVE)
                return _with_overview_pagination(result, todo_page=todo_page, act_page=act_page)
        except Exception:
            pass

    return _with_overview_pagination({
        "data_unavailable": True,
        "today_label": today_label,
        "today_iso": today_iso,
        "selected_year": clean_year,
        "selected_year_label": period_label,
        "sr_open_count": 0,
        "sr_last_sync": "Data belum tersedia",
        "total_downtime_sec": 0,
        "top_downtime_summary": "-",
        "promosi_bulan_count": 0,
        "promosi_done_count": 0,
        "promosi_pir_count": 0,
        "bar_chart": _build_bar_chart({k: 0 for k in WORKSPACE_ACTIVITY_TYPES}),
        "todo_in_progress": [],
        "todo_in_progress_count": 0,
        "recent_activities": [],
        "next_meeting": {"tanggal": "-", "waktu": "-", "nama_aktifitas": "Data agenda belum tersedia", "pic": "-"},
        "current_month_label": period_label,
    }, todo_page=todo_page, act_page=act_page)


def _month_sheet_from_iso(iso_date: str) -> tuple[str, str, int]:
    try:
        dt = datetime.strptime(iso_date.strip(), "%Y-%m-%d")
    except ValueError:
        dt = datetime.now()
    display_date = f"{dt.day:02d} {_SHORT_MONTHS_ID[dt.month - 1]} {dt.year}"
    sheet_name = f"{_MONTHS_ID[dt.month - 1]} {dt.year}"
    return display_date, sheet_name, dt.year


async def create_workspace_activity(
    user: dict[str, Any],
    *,
    tanggal: str,
    jenis: str,
    sistem: str,
    nama_aktifitas: str,
    no_cr_ir: str,
    diskripsi: str = "",
    uic: str = "",
    keterangan: str = "",
    status: str = "Done",
    downtime: Optional[dict[str, int]] = None,
) -> dict[str, Any]:
    """Append a new activity record into the matching monthly sheet following Code.gs column layout."""
    return await save_activity_log_entry(
        user, tanggal=tanggal, sistem=sistem, nama_aktifitas=nama_aktifitas,
        no_cr_ir=no_cr_ir, diskripsi=diskripsi, uic=uic,
        keterangan=keterangan or _normalize_activity_type(jenis), status=status,
        downtime=downtime,
    )


async def create_workspace_todo(
    user: dict[str, Any],
    *,
    kategori: str,
    judul: str,
    pic: str,
    target: str,
    keterangan: str = "",
) -> dict[str, Any]:
    """Add an active In-Progress To-Do item into the matching category sheet."""
    return await save_todo_entry(
        user, category=kategori, tanggal=target, nama_aktifitas=judul,
        status="In Progress", pic=pic, keterangan=keterangan,
    )


async def complete_workspace_todo(user: dict[str, Any], todo_id: str) -> bool:
    """Mark a To-Do as Done and auto-fill Tanggal Done."""
    return await update_todo_inline_status(user, item_id=todo_id, status="Done")


async def sync_raw_sr_ifm(user: dict[str, Any], *, year: str = "Semua") -> int:
    """Refresh the SR count from Google Sheets."""
    cache.invalidate("workspace:")
    result = await _read_workspace("getDashboard", {"year": year, "activityLimit": 6})
    return int((result.get("kpi") or {}).get("srAssigned", 0) or 0)


def _compute_annual_recap_kpis(items: list[dict[str, Any]]) -> dict[str, Any]:
    total_rows = len(items)
    unique_crs = {
        str(i.get("no_cr_ir", "")).strip().upper()
        for i in items
        if str(i.get("no_cr_ir", "")).strip() not in {"", "-"}
    }
    subtotal_cr_unik = len(unique_crs)
    statuses_low = [str(i.get("status", "")).strip().lower() for i in items]
    done_count = sum(1 for st in statuses_low if st == "done")
    done_repromote_count = sum(1 for st in statuses_low if st == "done repromote")
    repromote_count = sum(1 for st in statuses_low if st in {"repromote", "done repromote"})
    pir_count = sum(1 for st in statuses_low if st == "pir")
    fallback_count = sum(1 for st in statuses_low if st == "fallback")

    if total_rows > 0:
        success_pct = round(min(100.0, ((done_count + done_repromote_count) / total_rows) * 100), 1)
    else:
        success_pct = 0.0

    total_downtime = sum(int(i.get("downtime_total", 0) or 0) for i in items)
    avg_downtime = round(total_downtime / total_rows, 1) if total_rows > 0 else 0.0

    return {
        "total_rows": total_rows,
        "subtotal_cr_unik": subtotal_cr_unik,
        "done_count": done_count,
        "done_repromote_count": done_repromote_count,
        "repromote_count": repromote_count,
        "pir_count": pir_count,
        "fallback_count": fallback_count,
        "success_pct": success_pct,
        "total_downtime": total_downtime,
        "avg_downtime": avg_downtime,
    }


def _collect_status_filter_options(pool: list[dict[str, Any]]) -> list[str]:
    options: list[str] = ["Semua"]
    seen: set[str] = {"semua"}
    for st in ANNUAL_RECAP_STATUSES:
        low = st.lower()
        if low not in seen:
            seen.add(low)
            options.append(st)
    extra: list[str] = []
    for item in pool:
        st = str(item.get("status", "") or "").strip()
        if not st or len(st) > 32:
            continue
        low = st.lower()
        if low not in seen:
            seen.add(low)
            extra.append(st)
    extra.sort(key=lambda x: (x == "-", x.lower()))
    options.extend(extra)
    return options


async def get_annual_recap_data(
    year: str = "Semua",
    sheet: str = "Semua",
    status: str = "Semua",
    query: str = "",
) -> dict[str, Any]:
    """Return consolidated Project/MR/SR/IR/Join 2023 entries and auto-calculated KPI strip."""
    clean_year = (year or "Semua").strip()
    if clean_year not in WORKSPACE_YEAR_OPTIONS:
        clean_year = "Semua"
    target_year = int(clean_year) if clean_year.isdigit() else None

    clean_sheet = (sheet or "Semua").strip()
    if clean_sheet not in ANNUAL_RECAP_SHEETS:
        clean_sheet = "Semua"

    clean_status = (status or "Semua").strip()
    q = (query or "").strip().lower()

    settings = get_settings()
    pool: list[dict[str, Any]] = []
    gas_loaded = False
    if settings.has_gas:
        cached_pool = cache.get("workspace:annual_recap_pool")
        if isinstance(cached_pool, list):
            pool = cached_pool
            gas_loaded = True
        else:
            try:
                remote = await _call_gas("POST", "getAllAnnualSheets")
                if remote and remote.get("ok") and isinstance(remote.get("sheets"), dict):
                    assembled: list[dict[str, Any]] = []
                    for raw_sheet_name, sheet_obj in remote["sheets"].items():
                        for idx, row in enumerate((sheet_obj or {}).get("items") or [], start=1):
                            assembled.append(
                                _normalize_codegs_activity_row(
                                    row,
                                    sheet_label=raw_sheet_name,
                                    fallback_idx=idx,
                                )
                            )
                    pool = assembled
                    gas_loaded = True
                    cache.set("workspace:annual_recap_pool", pool, ttl_seconds=settings.CACHE_TTL_ACTIVE)
            except Exception:
                pool = []


    filtered: list[dict[str, Any]] = []
    for item in pool:
        if target_year is not None and int(item.get("tahun", 0)) != target_year:
            continue
        if clean_sheet != "Semua" and str(item.get("sheet_name", "")).lower() != clean_sheet.lower():
            continue
        if clean_status != "Semua" and str(item.get("status", "")).strip().lower() != clean_status.lower():
            continue
        if q:
            hay = " ".join(
                [
                    str(item.get("sistem", "")),
                    str(item.get("nama_aktifitas", "")),
                    str(item.get("no_cr_ir", "")),
                    str(item.get("diskripsi", "")),
                    str(item.get("uic", "")),
                    str(item.get("keterangan", "")),
                    str(item.get("sheet_label", "")),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(item)

    today_label, today_iso = get_today_id_label()
    period_label = "Semua Tahun (2023–2026)" if target_year is None else f"Tahun {target_year}"

    return {
        "data_unavailable": not gas_loaded,
        "items": filtered,
        "kpis": _compute_annual_recap_kpis(filtered),
        "selected_year": clean_year,
        "selected_year_label": period_label,
        "selected_sheet": clean_sheet,
        "selected_status": clean_status,
        "status_filter_options": _collect_status_filter_options(pool),
        "query": query.strip(),
        "today_iso": today_iso,
        "today_label": today_label,
    }


async def create_annual_recap_entry(
    user: dict[str, Any],
    *,
    tanggal: str,
    sheet_name: str,
    sistem: str,
    no_cr_ir: str,
    nama_aktifitas: str,
    diskripsi: str = "",
    uic: str = "",
    keterangan: str = "",
    status: str = "Done",
    downtime: Optional[dict[str, int]] = None,
) -> dict[str, Any]:
    """Append a record matching Code.gs columns (`saveActivity` routes to monthly sheet)."""
    _, _, rec_year = _month_sheet_from_iso(tanggal)
    clean_sheet = sheet_name if sheet_name in ANNUAL_RECAP_SHEETS and sheet_name != "Semua" else "Project"
    clean_status = status if status in ANNUAL_RECAP_STATUSES else "Done"
    clean_uic = (uic or user.get("nama_lengkap") or user.get("username") or "Tim DCP").strip()
    clean_disk = (diskripsi or "-").strip() or "-"
    clean_ket = (keterangan or f"Kategori: {clean_sheet}").strip()
    dt_dict, dt_total, dt_parts = _normalize_downtime_dict(downtime, sistem=sistem)

    return await _write_workspace(
        "saveActivity",
        {
            "data": {
                "tanggal": tanggal,
                "sistem": sistem.strip(),
                "nama_aktifitas": nama_aktifitas.strip(),
                "no_cr_ir": (no_cr_ir or "-").strip() or "-",
                "diskripsi": clean_disk,
                "uic": clean_uic,
                "keterangan": clean_ket,
                "status": clean_status,
                "downtime": dt_dict,
            }
        },
        actor=user,
    )


# ============================================================================
# ACTIVITY & DEPLOYMENT LOG BULANAN (Bab 7.2.2 — 35+ Monthly Sheets)
# ============================================================================


_ACTIVITY_TYPE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<![a-z])cr(?![a-z])"), "Promosi CR"),
    (re.compile(r"(?<![a-z])mr(?![a-z])"), "Promosi MR"),
    (re.compile(r"(?<![a-z])ir(?![a-z])"), "Promosi IR"),
    (re.compile(r"(?<![a-z])sr(?![a-z])"), "Promosi SR"),
)


def _classify_activity_log_type(nama_aktifitas: str, no_cr_ir: str = "") -> str:
    # Prioritize Nama Aktifitas before No. CR/IR so e.g. 'promosi SR' with a CR ref stays Promosi SR.
    for text in ((nama_aktifitas or "").lower(), (no_cr_ir or "").lower()):
        if not text:
            continue
        for pat, label in _ACTIVITY_TYPE_PATTERNS:
            if pat.search(text):
                return label
    return "Aktifitas"


def _month_from_item(sheet_label: str, raw_date: Any) -> str:
    low = (sheet_label or "").strip().lower()
    for mo in _MONTHS_ID:
        if low.startswith(mo.lower()):
            return mo
    s = str(raw_date or "").strip()
    if len(s) >= 7 and s[4:5] == "-":
        try:
            m_idx = int(s[5:7])     
            if 1 <= m_idx <= 12:
                return _MONTHS_ID[m_idx - 1]
        except ValueError:
            pass
    return "-"


def _collect_field_filter_options(pool: list[dict[str, Any]], field: str) -> list[str]:
    seen: dict[str, str] = {}
    for item in pool:
        val = str(item.get(field, "") or "").strip()
        if not val or val == "-" or len(val) > 40:
            continue
        low = val.lower()
        if low not in seen:
            seen[low] = val
    return ["Semua"] + sorted(seen.values(), key=lambda x: x.lower())


def _compute_activities_kpis(items: list[dict[str, Any]]) -> dict[str, Any]:
    total_rows = len(items)
    cr_count = sum(1 for i in items if i.get("jenis_log") == "Promosi CR")
    mr_count = sum(1 for i in items if i.get("jenis_log") == "Promosi MR")
    ir_count = sum(1 for i in items if i.get("jenis_log") == "Promosi IR")
    sr_count = sum(1 for i in items if i.get("jenis_log") == "Promosi SR")
    promo_count = cr_count + mr_count + ir_count + sr_count

    statuses_low = [str(i.get("status", "")).strip().lower() for i in items]
    done_count = sum(1 for st in statuses_low if st in {"done", "done repromote"})
    pir_count = sum(1 for st in statuses_low if st == "pir")
    fallback_count = sum(1 for st in statuses_low if st == "fallback")
    total_downtime = sum(int(i.get("downtime_total", 0) or 0) for i in items)
    avg_downtime = round(total_downtime / total_rows, 1) if total_rows > 0 else 0.0

    return {
        "total_rows": total_rows,
        "promo_count": promo_count,
        "cr_count": cr_count,
        "mr_count": mr_count,
        "ir_count": ir_count,
        "sr_count": sr_count,
        "done_count": done_count,
        "pir_count": pir_count,
        "fallback_count": fallback_count,
        "total_downtime": total_downtime,
        "avg_downtime": avg_downtime,
    }


def _enrich_activity_log_item(raw: dict[str, Any], *, sheet_label: str, fallback_idx: int) -> dict[str, Any]:
    norm = _normalize_codegs_activity_row(raw, sheet_label=sheet_label, fallback_idx=fallback_idx)
    norm["sheet_name"] = norm["sheet_label"] or sheet_label
    norm["bulan"] = _month_from_item(norm["sheet_label"], norm["tanggal"])
    norm["jenis_log"] = _classify_activity_log_type(norm["nama_aktifitas"], norm["no_cr_ir"])
    return norm


async def _fetch_year_activities_from_gas(year_str: str) -> list[dict[str, Any]]:
    cache_key = f"workspace:activities:{year_str}"
    cached = cache.get(cache_key)
    if isinstance(cached, list):
        return cached

    remote = await _call_gas("POST", "getActivitiesByYear", {"year": year_str})
    if not remote or not remote.get("ok") or not isinstance(remote.get("months"), dict):
        raise WorkspaceDataError()

    assembled: list[dict[str, Any]] = []
    months_dict = remote["months"]
    for month_name in reversed(_MONTHS_ID):
        m_obj = months_dict.get(month_name) or {}
        sheet_lbl = str(m_obj.get("sheetName") or f"{month_name} {year_str}")
        raw_items = list(m_obj.get("items") or [])
        for idx, row in enumerate(reversed(raw_items), start=1):
            assembled.append(_enrich_activity_log_item(row, sheet_label=sheet_lbl, fallback_idx=idx))

    cache.set(cache_key, assembled, ttl_seconds=get_settings().CACHE_TTL_ACTIVE)
    return assembled


async def get_activities_log_data(
    year: str = "2026",
    month: str = "Semua",
    jenis: str = "Semua",
    sistem: str = "Semua",
    uic: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return monthly Activity & Deployment Log entries, dynamic filters, KPIs, and pagination."""
    clean_year = (year or "2026").strip()
    if clean_year not in WORKSPACE_YEAR_OPTIONS:
        clean_year = "2026"
    target_years = ["2026", "2025", "2024", "2023"] if clean_year == "Semua" else [clean_year]

    clean_month = (month or "Semua").strip()
    if clean_month not in ACTIVITY_MONTH_OPTIONS:
        clean_month = "Semua"
    clean_jenis = (jenis or "Semua").strip()
    if clean_jenis not in ACTIVITY_TYPE_FILTERS:
        clean_jenis = "Semua"
    clean_sistem = (sistem or "Semua").strip()
    clean_uic = (uic or "Semua").strip()
    clean_status = (status or "Semua").strip()
    q = (query or "").strip().lower()

    pool: list[dict[str, Any]] = []
    gas_loaded = False
    settings = get_settings()
    if settings.has_gas:
        try:
            year_batches = await asyncio.gather(*[_fetch_year_activities_from_gas(y) for y in target_years])
            for batch in year_batches:
                pool.extend(batch)
            gas_loaded = True
        except Exception:
            pool = []


    filtered: list[dict[str, Any]] = []
    for item in pool:
        if clean_month != "Semua" and item.get("bulan", "").lower() != clean_month.lower():
            continue
        if clean_jenis != "Semua" and item.get("jenis_log", "").lower() != clean_jenis.lower():
            continue
        if clean_sistem != "Semua" and str(item.get("sistem", "")).strip().lower() != clean_sistem.lower():
            continue
        if clean_uic != "Semua" and str(item.get("uic", "")).strip().lower() != clean_uic.lower():
            continue
        if clean_status != "Semua" and str(item.get("status", "")).strip().lower() != clean_status.lower():
            continue
        if q:
            hay = " ".join(
                [
                    str(item.get("tanggal", "")),
                    str(item.get("sheet_label", "")),
                    str(item.get("sistem", "")),
                    str(item.get("nama_aktifitas", "")),
                    str(item.get("no_cr_ir", "")),
                    str(item.get("diskripsi", "")),
                    str(item.get("uic", "")),
                    str(item.get("keterangan", "")),
                    str(item.get("status", "")),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(item)

    page_items, safe_page, total_pages = _paginate_slice(filtered, page, per_page=per_page)
    page_offset = (safe_page - 1) * per_page
    today_label, today_iso = get_today_id_label()
    period_label = "Semua Tahun (2023–2026)" if clean_year == "Semua" else f"Tahun {clean_year}"

    return {
        "data_unavailable": not gas_loaded,
        "items": page_items,
        "all_items": filtered,
        "kpis": _compute_activities_kpis(filtered),
        "page": safe_page,
        "total_pages": total_pages,
        "page_offset": page_offset,
        "selected_year": clean_year,
        "selected_year_label": period_label,
        "selected_month": clean_month,
        "selected_jenis": clean_jenis,
        "selected_sistem": clean_sistem,
        "selected_uic": clean_uic,
        "selected_status": clean_status,
        "sistem_filter_options": _collect_field_filter_options(pool, "sistem"),
        "uic_filter_options": _collect_field_filter_options(pool, "uic"),
        "status_filter_options": _collect_status_filter_options(pool),
        "query": query.strip(),
        "today_iso": today_iso,
        "today_label": today_label,
    }


async def save_activity_log_entry(
    user: dict[str, Any],
    *,
    tanggal: str,
    sistem: str,
    nama_aktifitas: str,
    no_cr_ir: str = "-",
    diskripsi: str = "",
    uic: str = "",
    keterangan: str = "",
    status: str = "Done",
    downtime: Optional[dict[str, int]] = None,
    sheet_name: str = "",
    row_number: int = 0,
    item_id: str = "",
) -> dict[str, Any]:
    """Create or edit an activity row in Code.gs monthly sheet (`saveActivity`), auto-routing by tanggal on create."""
    _, auto_sheet, rec_year = _month_sheet_from_iso(tanggal)
    clean_sheet = (sheet_name or "").strip()
    is_edit = bool(clean_sheet and int(row_number or 0) >= 2)
    target_sheet = clean_sheet if is_edit else auto_sheet
    clean_title = nama_aktifitas.strip()
    clean_cr = (no_cr_ir or "-").strip() or "-"
    clean_uic = (uic or user.get("nama_lengkap") or user.get("username") or "Tim DCP").strip()
    clean_disk = (diskripsi or "-").strip() or "-"
    clean_ket = (keterangan or "-").strip() or "-"
    dt_dict, dt_total, dt_parts = _normalize_downtime_dict(downtime, sistem=sistem)

    entry = {
        "id": item_id or f"{target_sheet}::{row_number or 'new'}",
        "no": row_number or 1,
        "tahun": rec_year,
        "tanggal": tanggal.strip(),
        "sheet_name": target_sheet,
        "sheet_label": target_sheet,
        "bulan_sheet": target_sheet,
        "jenis": _normalize_activity_type(f"{clean_title} {clean_cr}"),
        "sistem": sistem.strip(),
        "nama_aktifitas": clean_title,
        "no_cr_ir": clean_cr,
        "diskripsi": clean_disk,
        "uic": clean_uic,
        "keterangan": clean_ket,
        "status": status.strip() or "Done",
        "downtime": dt_dict,
        "downtime_total": dt_total,
        "downtime_parts": dt_parts,
    }


    gas_data: dict[str, Any] = {
        "tanggal": tanggal.strip(),
        "sistem": entry["sistem"],
        "nama_aktifitas": clean_title,
        "no_cr_ir": clean_cr,
        "diskripsi": clean_disk,
        "uic": clean_uic,
        "keterangan": clean_ket,
        "status": entry["status"],
        "downtime": dt_dict,
    }
    if is_edit:
        gas_data["sheetName"] = clean_sheet
        gas_data["rowNumber"] = int(row_number)
    await _write_workspace("saveActivity", {"data": gas_data}, actor=user)

    return entry


async def delete_activity_log_entry(
    user: dict[str, Any],
    *,
    sheet_name: str = "",
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete an activity row from Code.gs monthly sheet (`deleteActivity`) and invalidate cache."""
    clean_sheet = (sheet_name or "").strip()
    r_num = int(row_number or 0)

    if not clean_sheet or r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteActivity",
      {"sheetName": clean_sheet, "rowNumber": r_num},
      actor=user,
    )
    return True


# ============================================================================
# TO-DO LIST MULTI-APLIKASI (Bab 7.2.3 — To-Do + Auto In-Progress)
# ============================================================================


def _normalize_todo_status(raw_status: Any) -> str:
    low = str(raw_status or "").strip().lower()
    if low.startswith("done"):
        return "Done"
    if low.startswith("cancel"):
        return "Cancel"
    return "In Progress"


def _resolve_todo_sheet_and_ui(raw_cat: Any) -> tuple[str, str]:
    raw = str(raw_cat or "").strip()
    low = raw.lower()
    if low in _TODO_SHEET_TO_UI:
        ui = _TODO_SHEET_TO_UI[low]
        return _TODO_UI_TO_SHEET[ui], ui
    for ui, sheet in _TODO_UI_TO_SHEET.items():
        if ui.lower() == low:
            return sheet, ui
    return "To Do", "General (To Do)"


def _normalize_codegs_todo_row(raw: dict[str, Any], *, fallback_idx: int = 1) -> dict[str, Any]:
    sheet_cat, ui_cat = _resolve_todo_sheet_and_ui(raw.get("category") or raw.get("kategori"))
    tanggal = str(raw.get("tanggal") or raw.get("target") or "").strip() or "-"
    tanggal_done = str(raw.get("tanggal_done") or "").strip()
    status = _normalize_todo_status(raw.get("status"))
    start_yr = str(raw.get("start_year") or "").strip()
    if not start_yr and len(tanggal) >= 4 and tanggal[:4].isdigit():
        start_yr = tanggal[:4]
    done_yr = str(raw.get("done_year") or "").strip()
    if not done_yr and len(tanggal_done) >= 4 and tanggal_done[:4].isdigit():
        done_yr = tanggal_done[:4]
    eff_yr = str(raw.get("year") or raw.get("tahun") or "").strip()
    if not eff_yr:
        eff_yr = (done_yr if status == "Done" and done_yr else start_yr) or str(datetime.now().year)
    if not start_yr:
        start_yr = eff_yr

    nama = str(raw.get("nama_aktifitas") or raw.get("judul") or "").strip() or "-"
    pic = str(raw.get("pic") or "").strip() or "-"
    ket = str(raw.get("keterangan") or "").strip() or "-"
    rec_id = str(raw.get("id") or f"{sheet_cat}::{fallback_idx}")
    row_num = int(rec_id.split("::", 1)[1]) if "::" in rec_id and rec_id.split("::", 1)[1].isdigit() else 0

    return {
        "id": rec_id,
        "row_number": row_num,
        "category_sheet": sheet_cat,
        "category": ui_cat,
        "year": eff_yr,
        "start_year": start_yr,
        "done_year": done_yr,
        "tanggal": tanggal,
        "nama_aktifitas": nama,
        "status": status,
        "tanggal_done": tanggal_done,
        "pic": pic,
        "keterangan": ket,
        "is_carryover": bool(start_yr and eff_yr and start_yr != eff_yr),
    }


def _todo_sort_key(item: dict[str, Any]) -> str:
    candidates = [
        val[:10]
        for val in (item.get("tanggal_done", ""), item.get("tanggal", ""))
        if len(val) >= 10 and val[4:5] == "-"
    ]
    if candidates:
        return max(candidates)
    return f"0000-{item.get('year', '0000')}"


async def _fetch_all_todos_from_gas() -> Optional[dict[str, list[dict[str, Any]]]]:
    cache_key = "workspace:todos:all"
    cached = cache.get(cache_key)
    if isinstance(cached, dict) and "items" in cached:
        return cached

    remote = await _call_gas("POST", "getToDo", {"category": "ALL", "year": "ALL"})
    if not remote or not remote.get("ok"):
        return None

    items = [
        _normalize_codegs_todo_row(row, fallback_idx=idx)
        for idx, row in enumerate(remote.get("items") or [], start=1)
    ]
    in_prog = [
        _normalize_codegs_todo_row(row, fallback_idx=idx)
        for idx, row in enumerate(remote.get("inProgress") or [], start=1)
    ]
    items.sort(key=_todo_sort_key, reverse=True)
    in_prog.sort(key=_todo_sort_key, reverse=True)

    payload = {"items": items, "in_progress": in_prog}
    cache.set(cache_key, payload, ttl_seconds=get_settings().CACHE_TTL_ACTIVE)
    return payload


def _compute_todos_kpis(items: list[dict[str, Any]], in_progress_all_years: int) -> dict[str, Any]:
    total_rows = len(items)
    in_prog_count = sum(1 for i in items if i.get("status") == "In Progress")
    done_count = sum(1 for i in items if i.get("status") == "Done")
    cancel_count = sum(1 for i in items if i.get("status") == "Cancel")
    carryover_count = sum(1 for i in items if i.get("is_carryover"))
    done_pct = round((done_count / total_rows) * 100, 1) if total_rows > 0 else 0.0
    return {
        "total_rows": total_rows,
        "in_progress_count": in_prog_count,
        "in_progress_all_years": in_progress_all_years,
        "done_count": done_count,
        "cancel_count": cancel_count,
        "carryover_count": carryover_count,
        "done_pct": done_pct,
    }


async def get_todos_page_data(
    year: str = "2026",
    category: str = "Semua",
    status: str = "Semua",
    pic: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return To-Do rows, cross-year In-Progress panel, tab counts, KPIs, and pagination."""
    clean_year = (year or "2026").strip()
    if clean_year not in WORKSPACE_YEAR_OPTIONS:
        clean_year = "2026"

    raw_cat = (category or "Semua").strip()
    if raw_cat == "Semua":
        clean_category = "Semua"
    else:
        _, resolved_ui = _resolve_todo_sheet_and_ui(raw_cat)
        clean_category = resolved_ui

    clean_status = (status or "Semua").strip()
    if clean_status not in TODO_STATUS_FILTER_OPTIONS:
        clean_status = "Semua"
    clean_pic = (pic or "Semua").strip()
    q = (query or "").strip().lower()

    all_items: list[dict[str, Any]] = []
    in_progress_pool: list[dict[str, Any]] = []
    gas_loaded = False

    if get_settings().has_gas:
        try:
            remote_bundle = await _fetch_all_todos_from_gas()
            if remote_bundle is not None:
                all_items = list(remote_bundle["items"])
                in_progress_pool = list(remote_bundle["in_progress"])
                gas_loaded = True
        except Exception:
            all_items = []
            in_progress_pool = []


    # Match Code.gs carryover year filtering: item shown in start_year, done_year, or effective year
    year_items = [
        item
        for item in all_items
        if clean_year == "Semua"
        or clean_year in {item.get("year"), item.get("start_year"), item.get("done_year")}
    ]

    tab_counts: dict[str, int] = {"Semua": len(year_items)}
    for cat_ui in WORKSPACE_TODO_CATEGORIES:
        tab_counts[cat_ui] = sum(1 for it in year_items if it.get("category") == cat_ui)

    in_progress_scoped = [
        it
        for it in in_progress_pool
        if clean_category == "Semua" or it.get("category") == clean_category
    ]
    in_progress_by_year: dict[str, int] = {}
    for it in in_progress_scoped:
        yr = str(it.get("start_year") or it.get("year") or "-")
        in_progress_by_year[yr] = in_progress_by_year.get(yr, 0) + 1
    in_progress_year_summary = sorted(in_progress_by_year.items(), key=lambda kv: kv[0], reverse=True)

    category_items = [
        it
        for it in year_items
        if clean_category == "Semua" or it.get("category") == clean_category
    ]

    filtered: list[dict[str, Any]] = []
    for item in category_items:
        if clean_status != "Semua" and item.get("status") != clean_status:
            continue
        if clean_pic != "Semua" and item.get("pic", "").strip().lower() != clean_pic.lower():
            continue
        if q:
            hay = " ".join(
                [
                    str(item.get("category", "")),
                    str(item.get("tanggal", "")),
                    str(item.get("nama_aktifitas", "")),
                    str(item.get("status", "")),
                    str(item.get("tanggal_done", "")),
                    str(item.get("pic", "")),
                    str(item.get("keterangan", "")),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(item)

    page_items, safe_page, total_pages = _paginate_slice(filtered, page, per_page=per_page)
    page_offset = (safe_page - 1) * per_page
    today_label, today_iso = get_today_id_label()
    period_label = "Semua Tahun (2023–2026)" if clean_year == "Semua" else f"Tahun {clean_year}"

    return {
        "data_unavailable": not gas_loaded,
        "items": page_items,
        "all_items": filtered,
        "in_progress_items": in_progress_scoped,
        "in_progress_total": len(in_progress_scoped),
        "in_progress_year_summary": in_progress_year_summary,
        "tab_counts": tab_counts,
        "kpis": _compute_todos_kpis(filtered, len(in_progress_scoped)),
        "page": safe_page,
        "total_pages": total_pages,
        "page_offset": page_offset,
        "selected_year": clean_year,
        "selected_year_label": period_label,
        "selected_category": clean_category,
        "selected_status": clean_status,
        "selected_pic": clean_pic,
        "pic_filter_options": _collect_field_filter_options(all_items, "pic"),
        "query": query.strip(),
        "today_iso": today_iso,
        "today_label": today_label,
    }


async def save_todo_entry(
    user: dict[str, Any],
    *,
    category: str,
    tanggal: str,
    nama_aktifitas: str,
    status: str = "In Progress",
    tanggal_done: str = "",
    pic: str = "",
    keterangan: str = "",
    item_id: str = "",
) -> dict[str, Any]:
    """Create or update a To-Do row in the matching Code.gs category sheet (`saveToDo`)."""
    sheet_cat, ui_cat = _resolve_todo_sheet_and_ui(category)
    clean_status = _normalize_todo_status(status)
    _, today_iso = get_today_id_label()
    clean_tgl = (tanggal or "").strip() or today_iso
    clean_done = ((tanggal_done or "").strip() or today_iso) if clean_status == "Done" else ""
    clean_title = nama_aktifitas.strip()
    clean_pic = (pic or user.get("nama_lengkap") or user.get("username") or "Tim DCP").strip()
    clean_ket = (keterangan or "").strip()
    clean_id = (item_id or "").strip()
    if clean_id and "::" not in clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")


    gas_data: dict[str, Any] = {
        "category": sheet_cat,
        "tanggal": clean_tgl,
        "nama_aktifitas": clean_title,
        "status": clean_status,
        "tanggal_done": clean_done,
        "pic": clean_pic,
        "keterangan": clean_ket,
    }
    if "::" in clean_id:
        gas_data["id"] = clean_id
    await _write_workspace("saveToDo", {"data": gas_data}, actor=user)

    return {
        "id": clean_id or "NEW",
        "category": ui_cat,
        "category_sheet": sheet_cat,
        "tanggal": clean_tgl,
        "nama_aktifitas": clean_title,
        "status": clean_status,
        "tanggal_done": clean_done,
        "pic": clean_pic,
        "keterangan": clean_ket,
    }


async def update_todo_inline_status(
    user: dict[str, Any],
    *,
    item_id: str,
    status: str,
) -> bool:
    """Update only To-Do status (and auto-fill/clear Tanggal Done) using Code.gs inlineField='status'."""
    clean_id = (item_id or "").strip()
    if not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    clean_status = _normalize_todo_status(status)
    _, today_iso = get_today_id_label()
    clean_done = today_iso if clean_status == "Done" else ""

    if "::" not in clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "saveToDo",
      {
          "inlineField": "status",
          "data": {"id": clean_id, "status": clean_status, "tanggal_done": clean_done},
      },
      actor=user,
    )
    return True


async def delete_todo_entry(user: dict[str, Any], *, item_id: str) -> bool:
    """Delete a To-Do row via Code.gs (`deleteToDo`) and invalidate cache."""
    clean_id = (item_id or "").strip()
    if "::" not in clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteToDo",
      {"id": clean_id},
      actor=user,
    )
    return True


# ============================================================================
# LIST MEETING & NOTULENSI (Bab 7.2.4 — Sheet List Meeting)
# ============================================================================


def _normalize_codegs_meeting_row(raw: dict[str, Any], *, fallback_idx: int = 1) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or raw.get("row_number") or 0)
    tanggal = str(raw.get("tanggal") or "").strip() or "-"
    yr = str(_extract_year_int("", tanggal))
    hasil = str(raw.get("update_hasil") or "").strip()
    return {
        "id": str(raw.get("id") or f"MT-{r_num or fallback_idx}"),
        "row_number": r_num,
        "no": raw.get("no", fallback_idx),
        "year": yr,
        "tanggal": tanggal,
        "waktu": str(raw.get("waktu") or "").strip() or "-",
        "nama_aktifitas": str(raw.get("nama_aktifitas") or "").strip() or "-",
        "update_hasil": hasil,
        "has_notulen": bool(hasil),
        "pic": str(raw.get("pic") or "").strip() or "-",
        "keterangan": str(raw.get("keterangan") or "").strip() or "-",
    }


async def _fetch_all_meetings_from_gas() -> Optional[list[dict[str, Any]]]:
    cache_key = "workspace:meetings:all"
    cached = cache.get(cache_key)
    if isinstance(cached, list):
        return cached

    remote = await _call_gas("POST", "getMeetings", {})
    if not remote or not remote.get("ok"):
        return None

    items = [
        _normalize_codegs_meeting_row(row, fallback_idx=idx)
        for idx, row in enumerate(remote.get("items") or [], start=1)
    ]
    cache.set(cache_key, items, ttl_seconds=get_settings().CACHE_TTL_ACTIVE)
    return items


async def get_meetings_page_data(
    year: str = "Semua",
    notulen: str = "Semua",
    pic: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return List Meeting rows from Sheet 'List Meeting' with filter & pagination."""
    clean_year = (year or "Semua").strip()
    if clean_year not in WORKSPACE_YEAR_OPTIONS:
        clean_year = "Semua"
    clean_notulen = (notulen or "Semua").strip()
    if clean_notulen not in MEETING_NOTULEN_FILTERS:
        clean_notulen = "Semua"
    clean_pic = (pic or "Semua").strip()
    q = (query or "").strip().lower()

    pool: Optional[list[dict[str, Any]]] = None
    if get_settings().has_gas:
        try:
            pool = await _fetch_all_meetings_from_gas()
        except Exception:
            pool = None

    data_unavailable = pool is None
    if pool is None:
        pool = []

    filtered: list[dict[str, Any]] = []
    for item in pool:
        if clean_year != "Semua" and item.get("year") != clean_year:
            continue
        if clean_notulen == "Sudah Ada Notulen" and not item.get("has_notulen"):
            continue
        if clean_notulen == "Belum Ada Notulen" and item.get("has_notulen"):
            continue
        if clean_pic != "Semua" and item.get("pic", "").strip().lower() != clean_pic.lower():
            continue
        if q:
            hay = " ".join(
                [
                    str(item.get("tanggal", "")),
                    str(item.get("waktu", "")),
                    str(item.get("nama_aktifitas", "")),
                    str(item.get("update_hasil", "")),
                    str(item.get("pic", "")),
                    str(item.get("keterangan", "")),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(item)

    page_items, safe_page, total_pages = _paginate_slice(filtered, page, per_page=per_page)
    page_offset = (safe_page - 1) * per_page
    today_label, today_iso = get_today_id_label()
    period_label = "Semua Tahun (2023–2026)" if clean_year == "Semua" else f"Tahun {clean_year}"

    return {
        "data_unavailable": data_unavailable,
        "items": page_items,
        "all_items": filtered,
        "total_rows": len(filtered),
        "page": safe_page,
        "total_pages": total_pages,
        "page_offset": page_offset,
        "selected_year": clean_year,
        "selected_year_label": period_label,
        "selected_notulen": clean_notulen,
        "selected_pic": clean_pic,
        "pic_filter_options": _collect_field_filter_options(pool, "pic"),
        "query": query.strip(),
        "today_iso": today_iso,
        "today_label": today_label,
    }


async def save_meeting_entry(
    user: dict[str, Any],
    *,
    tanggal: str,
    waktu: str = "",
    nama_aktifitas: str,
    update_hasil: str = "",
    pic: str = "",
    keterangan: str = "",
    row_number: int = 0,
    item_id: str = "",
) -> dict[str, Any]:
    """Create or update a Meeting row in Code.gs ('saveMeeting')."""
    _, today_iso = get_today_id_label()
    clean_tgl = (tanggal or "").strip() or today_iso
    clean_waktu = (waktu or "").strip()
    clean_title = nama_aktifitas.strip()
    clean_hasil = (update_hasil or "").strip()
    clean_pic = (pic or user.get("nama_lengkap") or user.get("username") or "Tim DCP").strip()
    clean_ket = (keterangan or "").strip()
    r_num = int(row_number or 0)
    is_edit = r_num >= 3


    gas_data: dict[str, Any] = {
        "tanggal": clean_tgl,
        "waktu": clean_waktu,
        "nama_aktifitas": clean_title,
        "update_hasil": clean_hasil,
        "pic": clean_pic,
        "keterangan": clean_ket,
    }
    if is_edit:
        gas_data["rowNumber"] = r_num
    await _write_workspace("saveMeeting", {"data": gas_data}, actor=user)

    return {
        "row_number": r_num,
        "tanggal": clean_tgl,
        "waktu": clean_waktu,
        "nama_aktifitas": clean_title,
        "update_hasil": clean_hasil,
        "pic": clean_pic,
        "keterangan": clean_ket,
    }


async def delete_meeting_entry(user: dict[str, Any], *, row_number: int = 0, item_id: str = "") -> bool:
    """Delete a row from 'List Meeting' via Code.gs ('deleteMeeting') and invalidate cache."""
    r_num = int(row_number or 0)

    if r_num < 3:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteMeeting",
      {"rowNumber": r_num},
      actor=user,
    )
    return True


# ============================================================================
# LIST TICKET & SLA BNIDIRECT (WTI) (Bab 7.2.5 — Sheet List Ticket & SLA BNIDirect)
# ============================================================================


def _normalize_ticket_status(raw_status: Any) -> str:
    low = str(raw_status or "").strip().lower()
    if low.startswith("done") or low.startswith("closed"):
        return "Done"
    return "In Progress"


def _extract_optional_year(raw_date: Any) -> str:
    s = str(raw_date or "").strip()
    if len(s) >= 4 and s[:4].isdigit():
        return s[:4]
    for part in s.split():
        if part.isdigit() and len(part) == 4:
            return part
    return ""


def _compute_age_days(start_ymd: str, end_ymd: str) -> Optional[int]:
    if not (len(start_ymd) >= 10 and start_ymd[4:5] == "-" and len(end_ymd) >= 10 and end_ymd[4:5] == "-"):
        return None
    try:
        d1 = datetime.strptime(start_ymd[:10], "%Y-%m-%d").date()
        d2 = datetime.strptime(end_ymd[:10], "%Y-%m-%d").date()
        return max(0, (d2 - d1).days)
    except ValueError:
        return None


def _normalize_codegs_ticket_row(raw: dict[str, Any], *, fallback_idx: int = 1) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or raw.get("row_number") or 0)
    status = _normalize_ticket_status(raw.get("status"))
    tgl_assign = str(raw.get("tanggal_assign") or "").strip() or "-"
    tgl_closed = str(raw.get("tanggal_closed") or "").strip()
    _, today_iso = get_today_id_label()

    raw_age = raw.get("age_days")
    if raw_age is not None and raw_age != "":
        try:
            age_days: Optional[int] = max(0, int(float(raw_age)))
        except (TypeError, ValueError):
            age_days = None
    else:
        age_days = _compute_age_days(tgl_assign, (tgl_closed or today_iso) if status == "Done" else today_iso)

    return {
        "id": str(raw.get("id") or f"TK-{r_num or fallback_idx}"),
        "row_number": r_num,
        "no": raw.get("no", fallback_idx),
        "year": _extract_optional_year(tgl_assign),
        "no_ticket": str(raw.get("no_ticket") or "").strip() or "-",
        "tanggal_assign": tgl_assign,
        "tanggal_closed": tgl_closed,
        "age_days": age_days,
        "nama_aktifitas": str(raw.get("nama_aktifitas") or "").strip() or "-",
        "layanan": str(raw.get("layanan") or "").strip() or "-",
        "status": status,
        "pic": str(raw.get("pic") or "").strip() or "-",
        "keterangan": str(raw.get("keterangan") or "").strip() or "-",
    }


def _normalize_codegs_sla_row(raw: dict[str, Any], *, fallback_idx: int = 1) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or raw.get("row_number") or 0)
    status = _normalize_ticket_status(raw.get("status"))
    tgl = str(raw.get("tanggal") or "").strip() or "-"
    tgl_done = str(raw.get("tanggal_done") or "").strip()
    return {
        "id": str(raw.get("id") or f"SLA-{r_num or fallback_idx}"),
        "row_number": r_num,
        "no": raw.get("no", fallback_idx),
        "year": _extract_optional_year(tgl),
        "tanggal": tgl,
        "nama_aktifitas": str(raw.get("nama_aktifitas") or "").strip() or "-",
        "status": status,
        "tanggal_done": tgl_done,
        "pic": str(raw.get("pic") or "").strip() or "-",
        "keterangan": str(raw.get("keterangan") or "").strip() or "-",
    }


async def _fetch_tickets_and_sla_from_gas() -> Optional[dict[str, list[dict[str, Any]]]]:
    cache_key = "workspace:tickets_sla:all"
    cached = cache.get(cache_key)
    if isinstance(cached, dict) and "tickets" in cached and "sla" in cached:
        return cached

    remote = await _call_gas("POST", "getTicketsAndSla", {})
    if not remote or not remote.get("ok"):
        return None

    tickets = [
        _normalize_codegs_ticket_row(row, fallback_idx=idx)
        for idx, row in enumerate(reversed(list(remote.get("tickets") or [])), start=1)
    ]
    sla = [
        _normalize_codegs_sla_row(row, fallback_idx=idx)
        for idx, row in enumerate(reversed(list(remote.get("sla") or [])), start=1)
    ]
    bundle = {"tickets": tickets, "sla": sla}
    cache.set(cache_key, bundle, ttl_seconds=get_settings().CACHE_TTL_ACTIVE)
    return bundle


def _compute_sr_ifm_kpis(items: list[dict[str, Any]]) -> dict[str, Any]:
    total_rows = len(items)
    true_count = sum(1 for i in items if i.get("dedup_flag") == "TRUE")
    false_count = sum(1 for i in items if i.get("dedup_flag") == "FALSE")
    unique_change_ids = len({
        str(i.get("change_id", "")).strip()
        for i in items
        if str(i.get("change_id", "")).strip() not in {"", "-"}
    })
    statuses = [str(i.get("status", "")).strip().lower() for i in items]
    closed_count = sum(1 for s in statuses if s == "closed")
    assigned_count = sum(1 for s in statuses if s == "assigned")
    staged_count = sum(1 for s in statuses if s == "staged")
    closed_pct = round((closed_count / total_rows) * 100, 1) if total_rows > 0 else 0.0
    aging_gt8_count = sum(1 for i in items if "> 8" in i.get("grouping_aging", "") or ">8" in i.get("grouping_aging", ""))
    aging_lt2_count = sum(1 for i in items if "< 2" in i.get("grouping_aging", "") or "<2" in i.get("grouping_aging", ""))
    return {
        "total_rows": total_rows,
        "denom_rows": total_rows,
        "true_count": true_count,
        "false_count": false_count,
        "unique_change_ids": unique_change_ids,
        "closed_count": closed_count,
        "assigned_count": assigned_count,
        "staged_count": staged_count,
        "closed_pct": closed_pct,
        "aging_gt8_count": aging_gt8_count,
        "aging_lt2_count": aging_lt2_count,
    }


async def get_tickets_sla_page_data(
    section: str = "ticket",
    year: str = "Semua",
    status: str = "Semua",
    pic: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return dual-section List Ticket & SLA BNIDirect rows, filters, and pagination (no KPI cards)."""
    clean_section = "sla" if (section or "").strip().lower() == "sla" else "ticket"
    clean_year = (year or "Semua").strip()
    if clean_year not in WORKSPACE_YEAR_OPTIONS:
        clean_year = "Semua"
    clean_status = (status or "Semua").strip()
    if clean_status not in TICKET_STATUS_FILTERS:
        clean_status = "Semua"
    clean_pic = (pic or "Semua").strip()
    q = (query or "").strip().lower()

    bundle: Optional[dict[str, list[dict[str, Any]]]] = None
    if get_settings().has_gas:
        try:
            bundle = await _fetch_tickets_and_sla_from_gas()
        except Exception:
            bundle = None

    data_unavailable = bundle is None
    if bundle is None:
        bundle = {"tickets": [], "sla": []}

    tickets_pool = bundle["tickets"]
    sla_pool = bundle["sla"]
    active_pool = sla_pool if clean_section == "sla" else tickets_pool

    year_scoped = [it for it in active_pool if clean_year == "Semua" or it.get("year") == clean_year]
    in_progress_count = sum(1 for it in year_scoped if it.get("status") == "In Progress")
    done_count = sum(1 for it in year_scoped if it.get("status") == "Done")

    filtered: list[dict[str, Any]] = []
    for item in year_scoped:
        if clean_status != "Semua" and item.get("status") != clean_status:
            continue
        if clean_pic != "Semua" and item.get("pic", "").strip().lower() != clean_pic.lower():
            continue
        if q:
            hay = " ".join(
                [
                    str(item.get("no_ticket", "")),
                    str(item.get("tanggal_assign", item.get("tanggal", ""))),
                    str(item.get("tanggal_closed", item.get("tanggal_done", ""))),
                    str(item.get("nama_aktifitas", "")),
                    str(item.get("layanan", "")),
                    str(item.get("status", "")),
                    str(item.get("pic", "")),
                    str(item.get("keterangan", "")),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(item)

    page_items, safe_page, total_pages = _paginate_slice(filtered, page, per_page=per_page)
    page_offset = (safe_page - 1) * per_page
    today_label, today_iso = get_today_id_label()
    period_label = "Semua Tahun" if clean_year == "Semua" else f"Tahun {clean_year}"

    return {
        "data_unavailable": data_unavailable,
        "section": clean_section,
        "section_label": "SLA BNIDirect" if clean_section == "sla" else "List Ticket",
        "items": page_items,
        "all_items": filtered,
        "total_rows": len(filtered),
        "section_counts": {
            "ticket": len(tickets_pool),
            "sla": len(sla_pool),
        },
        "status_counts": {
            "Semua": len(year_scoped),
            "In Progress": in_progress_count,
            "Done": done_count,
        },
        "page": safe_page,
        "total_pages": total_pages,
        "page_offset": page_offset,
        "selected_year": clean_year,
        "selected_year_label": period_label,
        "selected_status": clean_status,
        "selected_pic": clean_pic,
        "pic_filter_options": _collect_field_filter_options(active_pool, "pic"),
        "query": query.strip(),
        "today_iso": today_iso,
        "today_label": today_label,
    }


async def save_ticket_entry(
    user: dict[str, Any],
    *,
    no_ticket: str = "",
    tanggal_assign: str = "",
    tanggal_closed: str = "",
    nama_aktifitas: str,
    layanan: str = "",
    status: str = "In Progress",
    pic: str = "",
    keterangan: str = "",
    row_number: int = 0,
    item_id: str = "",
) -> dict[str, Any]:
    """Create or update a ticket in Sheet 'List Ticket' via Code.gs ('saveTicket')."""
    _, today_iso = get_today_id_label()
    clean_status = _normalize_ticket_status(status)
    clean_assign = (tanggal_assign or "").strip() or today_iso
    clean_closed = ((tanggal_closed or "").strip() or today_iso) if clean_status == "Done" else ""
    clean_no = (no_ticket or "").strip()
    clean_title = nama_aktifitas.strip()
    clean_layanan = (layanan or "").strip()
    clean_pic = (pic or user.get("nama_lengkap") or user.get("username") or "Tim DCP").strip()
    clean_ket = (keterangan or "").strip()
    r_num = int(row_number or 0)
    is_edit = r_num >= 2


    gas_data: dict[str, Any] = {
        "no_ticket": clean_no,
        "tanggal_assign": clean_assign,
        "tanggal_closed": clean_closed,
        "nama_aktifitas": clean_title,
        "layanan": clean_layanan,
        "status": clean_status,
        "pic": clean_pic,
        "keterangan": clean_ket,
    }
    if is_edit:
        gas_data["rowNumber"] = r_num
    await _write_workspace("saveTicket", {"data": gas_data}, actor=user)

    return {"row_number": r_num, "status": clean_status}


async def save_sla_entry(
    user: dict[str, Any],
    *,
    tanggal: str = "",
    nama_aktifitas: str,
    status: str = "In Progress",
    tanggal_done: str = "",
    pic: str = "",
    keterangan: str = "",
    row_number: int = 0,
    item_id: str = "",
) -> dict[str, Any]:
    """Create or update an item in Sheet 'SLA BNIDirect' via Code.gs ('saveSla')."""
    _, today_iso = get_today_id_label()
    clean_status = _normalize_ticket_status(status)
    clean_tgl = (tanggal or "").strip() or today_iso
    clean_done = ((tanggal_done or "").strip() or today_iso) if clean_status == "Done" else ""
    clean_title = nama_aktifitas.strip()
    clean_pic = (pic or user.get("nama_lengkap") or user.get("username") or "Tim DCP").strip()
    clean_ket = (keterangan or "").strip()
    r_num = int(row_number or 0)
    is_edit = r_num >= 2


    gas_data: dict[str, Any] = {
        "tanggal": clean_tgl,
        "nama_aktifitas": clean_title,
        "status": clean_status,
        "tanggal_done": clean_done,
        "pic": clean_pic,
        "keterangan": clean_ket,
    }
    if is_edit:
        gas_data["rowNumber"] = r_num
    await _write_workspace("saveSla", {"data": gas_data}, actor=user)

    return {"row_number": r_num, "status": clean_status}


async def toggle_ticket_sla_status(
    user: dict[str, Any],
    *,
    section: str,
    status: str,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Safely update Ticket/SLA status preserving all existing fields from cache/remote."""
    clean_section = "sla" if (section or "").strip().lower() == "sla" else "ticket"
    r_num = int(row_number or 0)
    clean_id = (item_id or "").strip()
    next_status = _normalize_ticket_status(status)
    _, today_iso = get_today_id_label()

    try:
        bundle = await _fetch_tickets_and_sla_from_gas()
    except (httpx.HTTPError, ValueError) as exc:
        raise WorkspaceDataError() from exc
    if bundle is None:
        raise WorkspaceDataError()
    pool = bundle["sla"] if clean_section == "sla" else bundle["tickets"]

    match = next(
        (
            it
            for it in pool
            if (r_num >= 2 and it.get("row_number") == r_num) or (clean_id and it.get("id") == clean_id)
        ),
        None,
    )
    if not match:
        raise HTTPException(404, "Baris data tidak ditemukan.")

    un_dash = lambda v: "" if v == "-" else str(v or "")
    if clean_section == "sla":
        await save_sla_entry(
            user,
            tanggal=un_dash(match.get("tanggal")),
            nama_aktifitas=str(match.get("nama_aktifitas") or ""),
            status=next_status,
            tanggal_done=today_iso if next_status == "Done" else "",
            pic=un_dash(match.get("pic")),
            keterangan=un_dash(match.get("keterangan")),
            row_number=match.get("row_number", 0),
            item_id=match.get("id", ""),
        )
    else:
        await save_ticket_entry(
            user,
            no_ticket=un_dash(match.get("no_ticket")),
            tanggal_assign=un_dash(match.get("tanggal_assign")),
            tanggal_closed=today_iso if next_status == "Done" else "",
            nama_aktifitas=str(match.get("nama_aktifitas") or ""),
            layanan=un_dash(match.get("layanan")),
            status=next_status,
            pic=un_dash(match.get("pic")),
            keterangan=un_dash(match.get("keterangan")),
            row_number=match.get("row_number", 0),
            item_id=match.get("id", ""),
        )
    return True


async def delete_ticket_or_sla_entry(
    user: dict[str, Any],
    *,
    section: str,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete a row from 'List Ticket' or 'SLA BNIDirect' via Code.gs."""
    clean_section = "sla" if (section or "").strip().lower() == "sla" else "ticket"
    r_num = int(row_number or 0)
    action = "deleteSla" if clean_section == "sla" else "deleteTicket"

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(action, {"rowNumber": r_num}, actor=user)
    return True


# ============================================================================
# SR IFM PIPELINE (Bab 7.3.1 — 11 Sheet Pipeline + Dedup + Count per PIC)
# ============================================================================


def _normalize_codegs_sr_ifm_row(
    raw: dict[str, Any],
    *,
    sheet_type: str = "data",
    fallback_idx: int = 1,
) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or raw.get("row_number") or 0)
    raw_num = raw.get("number_of_task", "")
    num_task: Any = ""
    if raw_num != "" and raw_num is not None:
        try:
            num_task = int(float(raw_num))
        except (TypeError, ValueError):
            num_task = str(raw_num)

    flag = str(raw.get("dedup_flag") or "").strip().upper()
    if flag not in {"TRUE", "FALSE"}:
        flag = ""

    return {
        "id": str(raw.get("id") or f"{sheet_type}::{r_num or fallback_idx}"),
        "sheet_type": sheet_type,
        "row_number": r_num,
        "dedup_flag": flag,
        "request_id": str(raw.get("request_id") or "").strip() or "-",
        "change_id": str(raw.get("change_id") or "").strip() or "-",
        "rubrik_divisi": str(raw.get("rubrik_divisi") or "").strip() or "-",
        "divisi": str(raw.get("divisi") or "").strip() or "-",
        "department": str(raw.get("department") or "").strip() or "-",
        "requester": str(raw.get("requester") or "").strip() or "-",
        "layanan": str(raw.get("layanan") or "").strip() or "-",
        "detailed_description": str(raw.get("detailed_description") or "").strip(),
        "task_name": str(raw.get("task_name") or "").strip() or "-",
        "status": str(raw.get("status") or "").strip() or "-",
        "c_asignee_l": str(raw.get("c_asignee_l") or "").strip() or "-",
        "activate_time": str(raw.get("activate_time") or "").strip(),
        "grouping_aging": str(raw.get("grouping_aging") or "").strip() or "-",
        "number_of_task": num_task,
    }


def _normalize_count_sr_row(raw: dict[str, Any]) -> dict[str, Any]:
    closed = max(0, int(raw.get("closed", 0) or 0))
    open_cnt = max(0, int(raw.get("open", 0) or 0))
    total = max(closed + open_cnt, int(raw.get("total", closed + open_cnt) or 0))
    closed_pct = round((closed / total) * 100, 1) if total > 0 else 0.0
    return {
        "pic": str(raw.get("pic") or "-").strip() or "-",
        "closed": closed,
        "open": open_cnt,
        "total": total,
        "closed_pct": closed_pct,
    }


async def _fetch_sr_ifm_bundle_from_gas() -> Optional[dict[str, Any]]:
    cache_key = "workspace:sr_ifm:all"
    cached = cache.get(cache_key)
    if isinstance(cached, dict) and "data" in cached:
        return cached

    remote = await _call_gas("POST", "getSrIfm", {})
    if not remote or not remote.get("ok"):
        return None

    stage_raw = remote.get("stageSheets") or {}
    stages: dict[str, list[dict[str, Any]]] = {}
    for stage_key, _ in SR_IFM_STAGE_TABS:
        stage_items = (stage_raw.get(stage_key) or {}).get("items") or []
        stages[stage_key] = [
            _normalize_codegs_sr_ifm_row(row, sheet_type=stage_key, fallback_idx=idx)
            for idx, row in enumerate(stage_items, start=1)
        ]

    count_rows = [_normalize_count_sr_row(r) for r in (remote.get("countSheetRows") or [])]
    count_rows.sort(key=lambda r: (-r["total"], -r["closed"], r["pic"].lower()))

    bundle = {
        "data": [_normalize_codegs_sr_ifm_row(r, sheet_type="data", fallback_idx=i) for i, r in enumerate(remote.get("items") or [], start=1)],
        "raw": [_normalize_codegs_sr_ifm_row(r, sheet_type="raw", fallback_idx=i) for i, r in enumerate(remote.get("rawItems") or [], start=1)],
        "assigned": [_normalize_codegs_sr_ifm_row(r, sheet_type="assigned", fallback_idx=i) for i, r in enumerate(remote.get("assignedItems") or [], start=1)],
        "closed": [_normalize_codegs_sr_ifm_row(r, sheet_type="closed", fallback_idx=i) for i, r in enumerate(remote.get("closedItems") or [], start=1)],
        "stages": stages,
        "count_rows": count_rows,
    }
    cache.set(cache_key, bundle, ttl_seconds=get_settings().CACHE_TTL_ACTIVE)
    return bundle


def _compute_sr_ifm_kpis(items: list[dict[str, Any]]) -> dict[str, Any]:
    total_rows = len(items)
    true_count = sum(1 for i in items if i.get("dedup_flag") == "TRUE")
    false_count = sum(1 for i in items if i.get("dedup_flag") == "FALSE")
    unique_change_ids = len({
        str(i.get("change_id", "")).strip()
        for i in items
        if str(i.get("change_id", "")).strip() not in {"", "-"}
    })
    statuses = [str(i.get("status", "")).strip().lower() for i in items]
    closed_count = sum(1 for s in statuses if s == "closed")
    assigned_count = sum(1 for s in statuses if s == "assigned")
    staged_count = sum(1 for s in statuses if s == "staged")
    closed_pct = round((closed_count / total_rows) * 100, 1) if total_rows > 0 else 0.0
    aging_gt8_count = sum(1 for i in items if "> 8" in i.get("grouping_aging", "") or ">8" in i.get("grouping_aging", ""))
    aging_lt2_count = sum(1 for i in items if "< 2" in i.get("grouping_aging", "") or "<2" in i.get("grouping_aging", ""))
    return {
        "total_rows": total_rows,
        "denom_rows": total_rows,
        "true_count": true_count,
        "false_count": false_count,
        "unique_change_ids": unique_change_ids,
        "closed_count": closed_count,
        "assigned_count": assigned_count,
        "staged_count": staged_count,
        "closed_pct": closed_pct,
        "aging_gt8_count": aging_gt8_count,
        "aging_lt2_count": aging_lt2_count,
    }


async def get_sr_ifm_page_data(
    tab: str = "data",
    stage: str = "non_prod",
    dedup: str = "Semua",
    rubrik: str = "Semua",
    status: str = "Semua",
    aging: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return SR IFM Pipeline datasets across Data, Assigned, Closed, Count per PIC, Tahapan Task, and Raw."""
    valid_tabs = {k for k, _ in SR_IFM_TABS}
    clean_tab = (tab or "data").strip().lower()
    if clean_tab not in valid_tabs:
        clean_tab = "data"

    valid_stages = {k for k, _ in SR_IFM_STAGE_TABS}
    clean_stage = (stage or "non_prod").strip().lower()
    if clean_stage not in valid_stages:
        clean_stage = "non_prod"

    clean_dedup = (dedup or "Semua").strip().upper()
    if clean_dedup not in {"TRUE", "FALSE"}:
        clean_dedup = "Semua"
    clean_rubrik = (rubrik or "Semua").strip()
    clean_status = (status or "Semua").strip()
    clean_aging = (aging or "Semua").strip()
    q = (query or "").strip().lower()

    bundle: Optional[dict[str, Any]] = None
    if get_settings().has_gas:
        try:
            bundle = await _fetch_sr_ifm_bundle_from_gas()
        except Exception:
            bundle = None

    data_unavailable = bundle is None
    if bundle is None:
        bundle = {
            "data": [], "raw": [], "assigned": [], "closed": [],
            "stages": {"non_prod": [], "testing_non_prod": [], "prod": []},
            "count_rows": [],
        }

    stage_counts = {k: len(bundle["stages"].get(k, [])) for k, _ in SR_IFM_STAGE_TABS}
    tab_counts = {
        "data": len(bundle["data"]),
        "assigned": len(bundle["assigned"]),
        "closed": len(bundle["closed"]),
        "count": len(bundle["count_rows"]),
        "stages": sum(stage_counts.values()),
        "raw": len(bundle["raw"]),
    }

    if clean_tab == "count":
        filtered_counts = [
            c for c in bundle["count_rows"]
            if not q or q in c["pic"].lower()
        ]
        count_summary = {
            "closed": sum(c["closed"] for c in filtered_counts),
            "open": sum(c["open"] for c in filtered_counts),
            "total": sum(c["total"] for c in filtered_counts),
        }
        denom = count_summary["total"]
        kpis = {
            "total_rows": len(filtered_counts),
            "denom_rows": denom,
            "true_count": 0,
            "false_count": 0,
            "unique_change_ids": denom,
            "closed_count": count_summary["closed"],
            "assigned_count": count_summary["open"],
            "staged_count": 0,
            "closed_pct": round((count_summary["closed"] / denom) * 100, 1) if denom > 0 else 0.0,
            "aging_gt8_count": 0,
            "aging_lt2_count": 0,
        }
        today_label, today_iso = get_today_id_label()
        return {
            "tab": "count",
            "tab_label": "Count per PIC",
            "stage": clean_stage,
            "is_writable": False,
            "supports_dedup": False,
            "items": [],
            "all_items": [],
            "count_rows": filtered_counts,
            "count_summary": count_summary,
            "kpis": kpis,
            "total_rows": len(filtered_counts),
            "tab_counts": tab_counts,
            "stage_counts": stage_counts,
            "page": 1,
            "total_pages": 1,
            "page_offset": 0,
            "selected_dedup": "Semua",
            "selected_rubrik": "Semua",
            "selected_status": "Semua",
            "selected_aging": "Semua",
            "rubrik_options": ["Semua"],
            "status_options": ["Semua"],
            "aging_options": ["Semua"],
            "query": query.strip(),
            "today_iso": today_iso,
            "today_label": today_label,
        }

    active_pool = (
        bundle["stages"].get(clean_stage, [])
        if clean_tab == "stages"
        else bundle.get(clean_tab, [])
    )
    filtered: list[dict[str, Any]] = []
    for item in active_pool:
        if clean_dedup != "Semua" and item.get("dedup_flag", "") != clean_dedup:
            continue
        if clean_rubrik != "Semua" and item.get("rubrik_divisi", "").strip().lower() != clean_rubrik.lower():
            continue
        if clean_status != "Semua" and item.get("status", "").strip().lower() != clean_status.lower():
            continue
        if clean_aging != "Semua" and item.get("grouping_aging", "").strip().lower() != clean_aging.lower():
            continue
        if q:
            hay = " ".join(
                [
                    str(item.get("request_id", "")),
                    str(item.get("change_id", "")),
                    str(item.get("rubrik_divisi", "")),
                    str(item.get("requester", "")),
                    str(item.get("layanan", "")),
                    str(item.get("task_name", "")),
                    str(item.get("detailed_description", "")),
                    str(item.get("c_asignee_l", "")),
                    str(item.get("status", "")),
                    str(item.get("grouping_aging", "")),
                ]
            ).lower()
            if q not in hay:
                continue
        filtered.append(item)

    page_items, safe_page, total_pages = _paginate_slice(filtered, page, per_page=per_page)
    page_offset = (safe_page - 1) * per_page
    today_label, today_iso = get_today_id_label()
    tab_label_map = dict(SR_IFM_TABS)
    stage_label_map = dict(SR_IFM_STAGE_TABS)
    active_label = (
        f"Tahapan · {stage_label_map.get(clean_stage, clean_stage)}"
        if clean_tab == "stages"
        else tab_label_map.get(clean_tab, clean_tab)
    )

    return {
        "data_unavailable": data_unavailable,
        "tab": clean_tab,
        "tab_label": active_label,
        "stage": clean_stage,
        "is_writable": clean_tab in SR_IFM_WRITABLE_SHEETS,
        "supports_dedup": clean_tab in {"data", "assigned"},
        "items": page_items,
        "all_items": filtered,
        "count_rows": [],
        "count_summary": {"closed": 0, "open": 0, "total": 0},
        "kpis": _compute_sr_ifm_kpis(filtered),
        "total_rows": len(filtered),
        "tab_counts": tab_counts,
        "stage_counts": stage_counts,
        "page": safe_page,
        "total_pages": total_pages,
        "page_offset": page_offset,
        "selected_dedup": clean_dedup,
        "selected_rubrik": clean_rubrik,
        "selected_status": clean_status,
        "selected_aging": clean_aging,
        "rubrik_options": _collect_field_filter_options(active_pool, "rubrik_divisi"),
        "status_options": _collect_field_filter_options(active_pool, "status"),
        "aging_options": _collect_field_filter_options(active_pool, "grouping_aging"),
        "query": query.strip(),
        "today_iso": today_iso,
        "today_label": today_label,
    }


async def save_sr_ifm_entry(
    user: dict[str, Any],
    *,
    sheet_type: str = "data",
    row_number: int = 0,
    request_id: str = "",
    change_id: str = "",
    rubrik_divisi: str = "",
    divisi: str = "",
    department: str = "",
    requester: str = "",
    layanan: str = "",
    detailed_description: str = "",
    task_name: str = "",
    status: str = "",
    c_asignee_l: str = "",
    activate_time: str = "",
    grouping_aging: str = "",
    number_of_task: str = "",
) -> dict[str, Any]:
    """Create or update a row in 'Data SR IFM' or 'Raw data SR IFM' via Code.gs (`saveSrIfm`)."""
    clean_type = (sheet_type or "data").strip().lower()
    if clean_type not in SR_IFM_WRITABLE_SHEETS:
        raise PermissionError("Sheet SR IFM ini bersifat Read-Only karena dikelola rumus otomatis di Google Sheets.")

    clean_req = (request_id or "").strip()
    clean_chg = (change_id or "").strip()
    clean_task = (task_name or "").strip()
    if not clean_req and not clean_chg and not clean_task:
        raise ValueError("Minimal isi Request ID, Change ID, atau TaskName.")

    r_num = int(row_number or 0)
    is_edit = r_num >= 2

    gas_data: dict[str, Any] = {
        "request_id": clean_req,
        "change_id": clean_chg,
        "rubrik_divisi": (rubrik_divisi or "").strip(),
        "divisi": (divisi or "").strip(),
        "department": (department or "").strip(),
        "requester": (requester or "").strip(),
        "layanan": (layanan or "").strip(),
        "detailed_description": (detailed_description or "").strip(),
        "task_name": clean_task,
        "status": (status or "").strip() or "Staged",
        "c_asignee_l": (c_asignee_l or "").strip(),
        "activate_time": (activate_time or "").strip(),
        "grouping_aging": (grouping_aging or "").strip(),
        "number_of_task": (number_of_task or "").strip(),
    }
    if is_edit:
        gas_data["rowNumber"] = r_num


    await _write_workspace(
        "saveSrIfm",
        {"sheetType": clean_type, "data": gas_data},
        actor=user,
    )

    return gas_data


async def delete_sr_ifm_entry(
    user: dict[str, Any],
    *,
    sheet_type: str = "data",
    row_number: int = 0,
) -> bool:
    """Delete a row from 'Data SR IFM' or 'Raw data SR IFM' via Code.gs (`deleteSrIfm`)."""
    clean_type = (sheet_type or "data").strip().lower()
    if clean_type not in SR_IFM_WRITABLE_SHEETS:
        raise PermissionError("Sheet SR IFM ini bersifat Read-Only karena dikelola rumus otomatis di Google Sheets.")

    r_num = int(row_number or 0)
    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteSrIfm",
      {"sheetType": clean_type, "rowNumber": r_num},
      actor=user,
    )
    return True


# ---------------------------------------------------------------------------
# Referensi SR MR & BA Deployment (Modul 8 — List referensi SR MR & BA Deployment)
# ---------------------------------------------------------------------------


def _sanitize_http_url(raw_url: Any) -> str:
    url = str(raw_url or "").strip()
    if url.lower().startswith(("https://", "http://")):
        return url
    return ""


def _normalize_codegs_referensi_sr_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or 0)
    raw_no = raw.get("no")
    no_val = int(raw_no) if isinstance(raw_no, (int, float)) else (str(raw_no).strip() if raw_no not in (None, "") else (idx + 1))
    item_id = str(raw.get("id") or "").strip() or (f"ref:{r_num}" if r_num > 0 else f"ref-local:{idx + 1}")
    return {
        "id": item_id,
        "rowNumber": r_num,
        "no": no_val,
        "tanggal_sr": str(raw.get("tanggal_sr") or "").strip(),
        "link_dok": str(raw.get("link_dok") or "").strip(),
        "link_url": _sanitize_http_url(raw.get("link_url")),
        "nama_aktifitas": str(raw.get("nama_aktifitas") or "").strip(),
        "corp": str(raw.get("corp") or "").strip(),
        "jenis_sr": str(raw.get("jenis_sr") or "").strip(),
        "dok_assesment_awal": str(raw.get("dok_assesment_awal") or "").strip(),
        "pic": str(raw.get("pic") or "").strip(),
        "status_dok": str(raw.get("status_dok") or "").strip(),
        "ket_dok": str(raw.get("ket_dok") or "").strip(),
        "status_sr": str(raw.get("status_sr") or "").strip(),
        "ket_sr": str(raw.get("ket_sr") or "").strip(),
    }


def _merge_ref_options(base: list[str], extra: Any, items: list[dict[str, Any]], key: str) -> list[str]:
    seen: dict[str, str] = {}
    for val in base:
        clean = str(val or "").strip()
        if clean:
            seen.setdefault(clean.lower(), clean)
    if isinstance(extra, list):
        for val in extra:
            clean = str(val or "").strip()
            if clean:
                seen.setdefault(clean.lower(), clean)
    for item in items:
        clean = str(item.get(key) or "").strip()
        if clean:
            seen.setdefault(clean.lower(), clean)
    return list(seen.values())


async def _fetch_referensi_and_ba_from_gas() -> Optional[dict[str, Any]]:
    """Shared cache for Code.gs `getReferensiAndBa` (used by Referensi SR MR & BA Deployment)."""
    settings = get_settings()
    if not settings.has_gas:
        return None
    cache_key = "workspace:ref_ba:all"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    res = await _call_gas("POST", "getReferensiAndBa", {})
    if res and res.get("ok"):
        cache.set(cache_key, res, ttl_seconds=settings.CACHE_TTL_ACTIVE)
        return res
    return None


async def get_referensi_sr_page_data(
    *,
    jenis: str = "Semua",
    status_dok: str = "Semua",
    status_sr: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return Referensi SR MR rows, filter options, and pagination aligned with Code.gs Modul 8."""
    raw_gas: Optional[dict[str, Any]] = None
    data_source = "unavailable"
    ref_exists = False
    if get_settings().has_gas:
        try:
            raw_gas = await _fetch_referensi_and_ba_from_gas()
            if raw_gas is not None:
                data_source = "gas"
                ref_exists = bool(raw_gas.get("refExists", True))
        except Exception:
            raw_gas = None

    if raw_gas is not None:
        raw_items = raw_gas.get("referensi") or []
        all_items = [_normalize_codegs_referensi_sr_row(row, idx) for idx, row in enumerate(raw_items)]
        ref_opts = raw_gas.get("refOptions") or {}
    else:
        all_items = []
        ref_opts = {}

    jenis_options = _merge_ref_options(REF_SR_JENIS_OPTIONS, ref_opts.get("jenisSr"), all_items, "jenis_sr")
    pic_options = _merge_ref_options([], None, all_items, "pic")
    status_dok_options = _merge_ref_options(REF_SR_STATUS_DOK_OPTIONS, ref_opts.get("statusDok"), all_items, "status_dok")
    status_sr_options = _merge_ref_options(REF_SR_STATUS_SR_OPTIONS, ref_opts.get("statusSr"), all_items, "status_sr")

    clean_jenis = (jenis or "Semua").strip()
    clean_status_dok = (status_dok or "Semua").strip()
    clean_status_sr = (status_sr or "Semua").strip()
    clean_query = (query or "").strip()
    q_low = clean_query.lower()

    filtered = list(all_items)
    if clean_jenis and clean_jenis != "Semua":
        filtered = [x for x in filtered if x["jenis_sr"].lower() == clean_jenis.lower()]
    if clean_status_dok and clean_status_dok != "Semua":
        filtered = [x for x in filtered if x["status_dok"].lower() == clean_status_dok.lower()]
    if clean_status_sr and clean_status_sr != "Semua":
        filtered = [x for x in filtered if x["status_sr"].lower() == clean_status_sr.lower()]
    if q_low:
        filtered = [
            x
            for x in filtered
            if q_low in x["nama_aktifitas"].lower()
            or q_low in x["link_dok"].lower()
            or q_low in x["corp"].lower()
            or q_low in x["pic"].lower()
            or q_low in x["dok_assesment_awal"].lower()
            or q_low in x["ket_dok"].lower()
            or q_low in x["ket_sr"].lower()
            or q_low in x["tanggal_sr"].lower()
        ]

    safe_per_page = max(1, min(100, int(per_page or 50)))
    filtered_count = len(filtered)
    paged_items, current_page, total_pages = _paginate_slice(filtered, page, per_page=safe_per_page)
    start_idx = (current_page - 1) * safe_per_page
    page_numbers = list(range(max(1, current_page - 2), min(total_pages, current_page + 2) + 1))
    today_label, today_iso = get_today_id_label()

    return {
        "data_unavailable": raw_gas is None,
        "data_source": data_source,
        "ref_exists": ref_exists,
        "today_label": today_label,
        "today_iso": today_iso,
        "total_count": len(all_items),
        "filtered_count": filtered_count,
        "items": paged_items,
        "all_items": filtered,
        "page": current_page,
        "per_page": safe_per_page,
        "total_pages": total_pages,
        "start_index": start_idx + 1 if filtered_count else 0,
        "end_index": min(start_idx + safe_per_page, filtered_count),
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "page_numbers": page_numbers,
        "jenis_options": jenis_options,
        "pic_options": pic_options,
        "status_dok_options": status_dok_options,
        "status_sr_options": status_sr_options,
        "jenis_filters": ["Semua"] + jenis_options,
        "status_dok_filters": ["Semua"] + status_dok_options,
        "status_sr_filters": ["Semua"] + status_sr_options,
        "filters": {
            "jenis": clean_jenis or "Semua",
            "status_dok": clean_status_dok or "Semua",
            "status_sr": clean_status_sr or "Semua",
            "q": clean_query,
        },
    }


async def save_referensi_sr_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    tanggal_sr: str = "",
    link_dok: str = "",
    link_url: str = "",
    nama_aktifitas: str = "",
    corp: str = "",
    jenis_sr: str = "",
    dok_assesment_awal: str = "",
    pic: str = "",
    status_dok: str = "",
    ket_dok: str = "",
    status_sr: str = "",
    ket_sr: str = "",
) -> dict[str, Any]:
    """Create or update a Referensi SR MR row via Code.gs (`saveReferensiSr`)."""
    clean_nama = (nama_aktifitas or "").strip()
    clean_link_dok = (link_dok or "").strip()
    if not clean_nama and not clean_link_dok:
        raise ValueError("Minimal isi Nama Aktifitas atau Link Dok.")

    r_num = int(row_number or 0)
    is_edit = r_num >= 2
    gas_data: dict[str, Any] = {
        "tanggal_sr": (tanggal_sr or "").strip(),
        "link_dok": clean_link_dok,
        "link_url": _sanitize_http_url(link_url),
        "nama_aktifitas": clean_nama,
        "corp": (corp or "").strip(),
        "jenis_sr": (jenis_sr or "").strip() or REF_SR_JENIS_OPTIONS[0],
        "dok_assesment_awal": (dok_assesment_awal or "").strip(),
        "pic": (pic or "").strip(),
        "status_dok": (status_dok or "").strip() or "In Progress",
        "ket_dok": (ket_dok or "").strip(),
        "status_sr": (status_sr or "").strip() or "Not Yet",
        "ket_sr": (ket_sr or "").strip(),
    }
    if is_edit:
        gas_data["rowNumber"] = r_num


    await _write_workspace(
        "saveReferensiSr",
        {"data": gas_data},
        actor=user,
    )

    return gas_data


async def delete_referensi_sr_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete a Referensi SR MR row via Code.gs (`deleteReferensiSr`)."""
    r_num = int(row_number or 0)
    clean_id = (item_id or "").strip()
    if r_num < 2 and not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteReferensiSr",
      {"rowNumber": r_num},
      actor=user,
    )
    return True


BA_DEPLOY_STATUS_SEED_OPTIONS = [
    "Note PVCS ada, BA deployment ada",
    "Note promote pvcs ada, BA Deployment ada",
    "Note promote pvcs ada, BA Deployment Repromote ada",
    "Note promote pvcs ada, BA Deployment ada (draft)",
    "Note promote pvcs ada, BA Deployment tdk ada",
    "Note promote pvcs tdk ada, BA Deployment tdk ada",
]


def _normalize_codegs_ba_deployment_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or 0)
    raw_no = raw.get("no")
    no_val = int(raw_no) if isinstance(raw_no, (int, float)) else (str(raw_no).strip() if raw_no not in (None, "") else (idx + 1))
    prod_date = str(raw.get("prod_date") or "").strip()
    item_id = str(raw.get("id") or "").strip() or (f"ba:{r_num}" if r_num > 0 else f"ba-local:{idx + 1}")
    return {
        "id": item_id,
        "rowNumber": r_num,
        "no": no_val,
        "prod_date": prod_date,
        "year": _extract_optional_year(prod_date),
        "sistem": str(raw.get("sistem") or "").strip(),
        "cr_ir_mr_no": str(raw.get("cr_ir_mr_no") or "").strip(),
        "description": str(raw.get("description") or "").strip(),
        "pic": str(raw.get("pic") or "").strip(),
        "status": str(raw.get("status") or "").strip(),
    }


async def get_ba_deployment_page_data(
    *,
    year: str = "Semua",
    sistem: str = "Semua",
    pic: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return BA Deployment rows, filters, and pagination aligned with Code.gs Modul 8."""
    raw_gas: Optional[dict[str, Any]] = None
    data_source = "unavailable"
    ba_exists = False
    if get_settings().has_gas:
        try:
            raw_gas = await _fetch_referensi_and_ba_from_gas()
            if raw_gas is not None:
                data_source = "gas"
                ba_exists = bool(raw_gas.get("baExists", True))
        except Exception:
            raw_gas = None

    if raw_gas is not None:
        raw_items = raw_gas.get("baItems") or []
        all_items = [_normalize_codegs_ba_deployment_row(row, idx) for idx, row in enumerate(raw_items)]
        ba_opts = raw_gas.get("baOptions") or {}
    else:
        all_items = []
        ba_opts = {}

    found_years = {x["year"] for x in all_items if x["year"]}
    for y in WORKSPACE_YEAR_OPTIONS:
        if y.isdigit():
            found_years.add(y)
    year_options = ["Semua"] + sorted(found_years, reverse=True)

    sistem_options = sorted(_merge_ref_options(WORKSPACE_SYSTEM_OPTIONS, ba_opts.get("sistem"), all_items, "sistem"), key=str.lower)
    pic_options = sorted(_merge_ref_options([], ba_opts.get("pic"), all_items, "pic"), key=str.lower)
    status_options = _merge_ref_options(BA_DEPLOY_STATUS_SEED_OPTIONS, ba_opts.get("status"), all_items, "status")

    clean_year = (year or "Semua").strip()
    clean_sistem = (sistem or "Semua").strip()
    clean_pic = (pic or "Semua").strip()
    clean_status = (status or "Semua").strip()
    clean_query = (query or "").strip()
    q_low = clean_query.lower()

    filtered = list(all_items)
    if clean_year and clean_year != "Semua":
        filtered = [x for x in filtered if x["year"] == clean_year]
    if clean_sistem and clean_sistem != "Semua":
        filtered = [x for x in filtered if x["sistem"].lower() == clean_sistem.lower()]
    if clean_pic and clean_pic != "Semua":
        filtered = [x for x in filtered if x["pic"].lower() == clean_pic.lower()]
    if clean_status and clean_status != "Semua":
        filtered = [x for x in filtered if x["status"].lower() == clean_status.lower()]
    if q_low:
        filtered = [
            x
            for x in filtered
            if q_low in x["cr_ir_mr_no"].lower()
            or q_low in x["sistem"].lower()
            or q_low in x["description"].lower()
            or q_low in x["pic"].lower()
            or q_low in x["status"].lower()
            or q_low in x["prod_date"].lower()
        ]

    safe_per_page = max(1, min(100, int(per_page or 50)))
    filtered_count = len(filtered)
    paged_items, current_page, total_pages = _paginate_slice(filtered, page, per_page=safe_per_page)
    start_idx = (current_page - 1) * safe_per_page
    today_label, today_iso = get_today_id_label()

    return {
        "data_unavailable": raw_gas is None,
        "data_source": data_source,
        "ba_exists": ba_exists,
        "today_label": today_label,
        "today_iso": today_iso,
        "total_count": len(all_items),
        "filtered_count": filtered_count,
        "items": paged_items,
        "all_items": filtered,
        "page": current_page,
        "per_page": safe_per_page,
        "total_pages": total_pages,
        "start_index": start_idx + 1 if filtered_count else 0,
        "end_index": min(start_idx + safe_per_page, filtered_count),
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "year_options": year_options,
        "sistem_options": sistem_options,
        "pic_options": pic_options,
        "status_options": status_options,
        "sistem_filters": ["Semua"] + sistem_options,
        "pic_filters": ["Semua"] + pic_options,
        "status_filters": ["Semua"] + status_options,
        "filters": {
            "year": clean_year or "Semua",
            "sistem": clean_sistem or "Semua",
            "pic": clean_pic or "Semua",
            "status": clean_status or "Semua",
            "q": clean_query,
        },
    }


async def save_ba_deployment_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    prod_date: str = "",
    sistem: str = "",
    cr_ir_mr_no: str = "",
    description: str = "",
    pic: str = "",
    status: str = "",
) -> dict[str, Any]:
    """Create or update a row in 'BA Deployment' via Code.gs (`saveBaDeployment`)."""
    clean_sistem = (sistem or "").strip()
    clean_cr = (cr_ir_mr_no or "").strip()
    clean_desc = (description or "").strip()
    if not clean_sistem and not clean_cr and not clean_desc:
        raise ValueError("Minimal isi Sistem, CR/IR/MR No., atau Description.")

    r_num = int(row_number or 0)
    is_edit = r_num >= 2
    gas_data: dict[str, Any] = {
        "prod_date": (prod_date or "").strip(),
        "sistem": clean_sistem,
        "cr_ir_mr_no": clean_cr,
        "description": clean_desc,
        "pic": (pic or "").strip(),
        "status": (status or "").strip() or BA_DEPLOY_STATUS_SEED_OPTIONS[-1],
    }
    if is_edit:
        gas_data["rowNumber"] = r_num


    await _write_workspace(
        "saveBaDeployment",
        {"data": gas_data},
        actor=user,
    )

    return gas_data


async def delete_ba_deployment_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete a BA Deployment row via Code.gs (`deleteBaDeployment`)."""
    r_num = int(row_number or 0)
    clean_id = (item_id or "").strip()
    if r_num < 2 and not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteBaDeployment",
      {"rowNumber": r_num},
      actor=user,
    )
    return True


# ---------------------------------------------------------------------------
# Maximize Uptime & Catatan Uptime (Modul 9 — "Uptime Terstruktur" & "catatan uptime")
# ---------------------------------------------------------------------------

UPTIME_CATATAN_TAB_KEY = "__catatan__"


def _normalize_codegs_uptime_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or 0)
    raw_no = raw.get("no")
    no_val = int(raw_no) if isinstance(raw_no, (int, float)) else (str(raw_no).strip() if raw_no not in (None, "") else (idx + 1))
    item_id = str(raw.get("id") or "").strip() or (f"up:{r_num}" if r_num > 0 else f"up-local:{idx + 1}")
    return {
        "id": item_id,
        "rowNumber": r_num,
        "tanggal": str(raw.get("tanggal") or "").strip(),
        "kategori": str(raw.get("kategori") or "").strip() or "Umum",
        "sub_kategori": str(raw.get("sub_kategori") or "").strip() or "Umum",
        "no": no_val,
        "aplikasi": str(raw.get("aplikasi") or "").strip(),
        "nama_aktifitas": str(raw.get("nama_aktifitas") or "").strip(),
        "pic": str(raw.get("pic") or "").strip(),
        "target": str(raw.get("target") or "").strip(),
        "plan": str(raw.get("plan") or "").strip(),
        "existing": str(raw.get("existing") or "").strip(),
        "keterangan": str(raw.get("keterangan") or "").strip(),
        "w2_maret": str(raw.get("w2_maret") or "").strip(),
        "w3_maret": str(raw.get("w3_maret") or "").strip(),
        "w4_maret": str(raw.get("w4_maret") or "").strip(),
        "progress_7_april": str(raw.get("progress_7_april") or "").strip(),
    }


def _normalize_codegs_catatan_uptime_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or 0)
    raw_no = raw.get("no")
    no_val = int(raw_no) if isinstance(raw_no, (int, float)) else (idx + 1)
    link_text = str(raw.get("link") or "").strip()
    link_url = _sanitize_http_url(raw.get("link_url") or (link_text if link_text.lower().startswith(("http://", "https://")) else ""))
    item_id = str(raw.get("id") or "").strip() or (f"cat:{r_num}" if r_num > 0 else f"cat-local:{idx + 1}")
    return {
        "id": item_id,
        "rowNumber": r_num,
        "no": no_val,
        "tanggal": str(raw.get("tanggal") or "").strip(),
        "nama_catatan": str(raw.get("nama_catatan") or "").strip(),
        "link": link_text,
        "link_url": link_url,
        "isi_catatan": str(raw.get("isi_catatan") or "").strip(),
    }


def _summarize_subkategori_existing(items: list[dict[str, Any]]) -> tuple[str, str]:
    if not items:
        return "0 Item · Kosong", "neutral"
    belum = sum(1 for x in items if "belum" in x["existing"].lower() or "tdk" in x["existing"].lower())
    manual = sum(1 for x in items if "manual" in x["existing"].lower())
    ada = len(items) - belum - manual
    parts: list[str] = []
    if ada > 0:
        parts.append(f"{ada} Aktif")
    if manual > 0:
        parts.append(f"{manual} Manual")
    if belum > 0:
        parts.append(f"{belum} Belum ada")
    label = " · ".join(parts) if parts else f"{len(items)} Baris"
    if belum >= len(items):
        return label, "danger"
    if belum > 0 or manual > 0:
        return label, "warning"
    return label, "success"


async def _fetch_uptime_from_gas() -> Optional[dict[str, Any]]:
    settings = get_settings()
    if not settings.has_gas:
        return None
    cache_key = "workspace:uptime:all"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    res = await _call_gas("POST", "getUptime", {})
    if res and res.get("ok"):
        cache.set(cache_key, res, ttl_seconds=settings.CACHE_TTL_ACTIVE)
        return res
    return None


async def get_maximize_uptime_page_data(
    *,
    tab: str = "",
    app_filter: str = "Semua",
    existing_filter: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return Maximize Uptime ('Uptime_terstruktur') & Catatan ('catatan uptime') page state."""
    raw_gas: Optional[dict[str, Any]] = None
    data_source = "unavailable"
    gas_needs_update = not get_settings().has_gas
    if get_settings().has_gas:
        try:
            raw_gas = await _fetch_uptime_from_gas()
            if raw_gas is not None:
                data_source = "gas"
            else:
                gas_needs_update = True
        except Exception:
            raw_gas = None
            gas_needs_update = True

    if raw_gas is not None:
        all_items = [_normalize_codegs_uptime_row(r, idx) for idx, r in enumerate(raw_gas.get("items") or [])]
        raw_cat_order = list(raw_gas.get("categories") or [])
        raw_sub_map = raw_gas.get("subCategories") or {}
        raw_notes = [_normalize_codegs_catatan_uptime_row(r, idx) for idx, r in enumerate(raw_gas.get("notes") or [])]
    else:
        all_items = []
        raw_cat_order = []
        raw_sub_map = {}
        raw_notes = []

    # Build ordered categories & sub-category lists from items + meta
    categories: list[str] = []
    cat_seen: dict[str, str] = {}
    subcats_by_cat: dict[str, list[str]] = {}
    sub_seen_by_cat: dict[str, set[str]] = {}

    def _reg(k: str, s: str = "") -> None:
        ck = str(k or "").strip()
        cs = str(s or "").strip()
        if not ck:
            return
        if ck.lower() not in cat_seen:
            cat_seen[ck.lower()] = ck
            categories.append(ck)
            subcats_by_cat[ck] = []
            sub_seen_by_cat[ck] = set()
        canonical_k = cat_seen[ck.lower()]
        if cs and cs.lower() not in sub_seen_by_cat[canonical_k]:
            sub_seen_by_cat[canonical_k].add(cs.lower())
            subcats_by_cat[canonical_k].append(cs)

    for c_name in raw_cat_order:
        _reg(c_name)
    for item in all_items:
        _reg(item["kategori"], item["sub_kategori"])
    for c_name, s_list in raw_sub_map.items():
        if isinstance(s_list, list):
            for s_name in s_list:
                _reg(c_name, s_name)

    app_options = sorted(_merge_ref_options([], None, all_items, "aplikasi"), key=str.lower)
    pic_options = sorted(_merge_ref_options([], None, all_items, "pic"), key=str.lower)
    existing_options = _merge_ref_options(["Ada", "PRTG", "Kibana / OCP", "Manual", "Belum ada"], None, all_items, "existing")

    clean_tab = (tab or "").strip()
    is_catatan_tab = clean_tab.lower() in {UPTIME_CATATAN_TAB_KEY, "catatan", "catatan uptime"}
    active_kategori = ""
    if not is_catatan_tab:
        for c_name in categories:
            if c_name.lower() == clean_tab.lower():
                active_kategori = c_name
                break
        if not active_kategori:
            active_kategori = categories[0] if categories else "Monitor Application Health"
            if active_kategori not in subcats_by_cat:
                _reg(active_kategori)

    clean_app = (app_filter or "Semua").strip()
    clean_existing = (existing_filter or "Semua").strip()
    clean_query = (query or "").strip()
    q_low = clean_query.lower()

    # Sub-groups & filtered rows for Active Category
    sub_groups: list[dict[str, Any]] = []
    cat_all_rows = [x for x in all_items if x["kategori"].lower() == active_kategori.lower()] if not is_catatan_tab else []
    cat_filtered_rows: list[dict[str, Any]] = []
    ordered_subcats = list(subcats_by_cat.get(active_kategori, []))

    if not is_catatan_tab:
        has_row_filters = (clean_app != "Semua") or (clean_existing != "Semua") or bool(q_low)
        for idx, sub_name in enumerate(ordered_subcats):
            raw_sub_rows = [x for x in cat_all_rows if x["sub_kategori"].lower() == sub_name.lower()]
            filtered_sub_rows = list(raw_sub_rows)
            if clean_app != "Semua":
                filtered_sub_rows = [x for x in filtered_sub_rows if x["aplikasi"].lower() == clean_app.lower()]
            if clean_existing != "Semua":
                filtered_sub_rows = [x for x in filtered_sub_rows if x["existing"].lower() == clean_existing.lower()]
            if q_low:
                filtered_sub_rows = [
                    x
                    for x in filtered_sub_rows
                    if q_low in x["aplikasi"].lower()
                    or q_low in x["nama_aktifitas"].lower()
                    or q_low in x["pic"].lower()
                    or q_low in x["target"].lower()
                    or q_low in x["plan"].lower()
                    or q_low in x["existing"].lower()
                    or q_low in x["keterangan"].lower()
                    or q_low in x["w2_maret"].lower()
                    or q_low in x["w3_maret"].lower()
                    or q_low in x["w4_maret"].lower()
                    or q_low in x["progress_7_april"].lower()
                    or q_low in x["sub_kategori"].lower()
                ]
            if has_row_filters and not filtered_sub_rows and q_low not in sub_name.lower():
                continue
            badge_label, badge_tone = _summarize_subkategori_existing(filtered_sub_rows if has_row_filters else raw_sub_rows)
            cat_filtered_rows.extend(filtered_sub_rows)
            sub_groups.append(
                {
                    "index": idx + 1,
                    "kategori": active_kategori,
                    "sub_kategori": sub_name,
                    "items": filtered_sub_rows,
                    "total_count": len(raw_sub_rows),
                    "filtered_count": len(filtered_sub_rows),
                    "summary_badge": badge_label,
                    "badge_tone": badge_tone,
                }
            )

    # Filtered & paginated Notes for Catatan Uptime tab
    filtered_notes = list(raw_notes)
    if is_catatan_tab and q_low:
        filtered_notes = [
            n
            for n in filtered_notes
            if q_low in n["nama_catatan"].lower()
            or q_low in n["isi_catatan"].lower()
            or q_low in n["link"].lower()
            or q_low in n["tanggal"].lower()
        ]
    safe_per_page = max(1, min(100, int(per_page or 50)))
    paged_notes, notes_page, notes_total_pages = _paginate_slice(filtered_notes, page, per_page=safe_per_page)
    notes_start = (notes_page - 1) * safe_per_page

    today_label, today_iso = get_today_id_label()

    return {
        "data_unavailable": raw_gas is None,
        "data_source": data_source,
        "gas_needs_update": gas_needs_update,
        "today_label": today_label,
        "today_iso": today_iso,
        "active_tab": UPTIME_CATATAN_TAB_KEY if is_catatan_tab else active_kategori,
        "is_catatan_tab": is_catatan_tab,
        "catatan_tab_key": UPTIME_CATATAN_TAB_KEY,
        "active_kategori": active_kategori,
        "categories": categories,
        "subcats_by_cat": subcats_by_cat,
        "active_subcats": ordered_subcats,
        "sub_groups": sub_groups,
        "cat_items": cat_filtered_rows,
        "all_uptime_items": all_items,
        "notes_total_count": len(raw_notes),
        "notes_filtered_count": len(filtered_notes),
        "notes": paged_notes,
        "all_notes": filtered_notes,
        "notes_page": notes_page,
        "notes_total_pages": notes_total_pages,
        "notes_start_index": notes_start + 1 if filtered_notes else 0,
        "notes_end_index": min(notes_start + safe_per_page, len(filtered_notes)),
        "notes_has_prev": notes_page > 1,
        "notes_has_next": notes_page < notes_total_pages,
        "app_options": app_options,
        "pic_options": pic_options,
        "existing_options": existing_options,
        "app_filters": ["Semua"] + app_options,
        "existing_filters": ["Semua"] + existing_options,
        "filters": {
            "app": clean_app or "Semua",
            "existing": clean_existing or "Semua",
            "q": clean_query,
        },
    }


async def save_uptime_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    tanggal: str = "",
    kategori: str = "",
    sub_kategori: str = "",
    no: str = "",
    aplikasi: str = "",
    nama_aktifitas: str = "",
    pic: str = "",
    target: str = "",
    plan: str = "",
    existing: str = "",
    keterangan: str = "",
    w2_maret: str = "",
    w3_maret: str = "",
    w4_maret: str = "",
    progress_7_april: str = "",
) -> dict[str, Any]:
    """Create or update a row in 'Uptime Terstruktur' via Code.gs (`saveUptime`)."""
    clean_kat = (kategori or "").strip()
    clean_sub = (sub_kategori or "").strip()
    clean_app = (aplikasi or "").strip()
    clean_act = (nama_aktifitas or "").strip()
    if not clean_kat or not clean_sub or (not clean_app and not clean_act):
        raise ValueError("Kategori, Sub Kategori, dan minimal Aplikasi atau Nama Aktifitas wajib diisi.")

    r_num = int(row_number or 0)
    is_edit = r_num >= 2
    gas_data: dict[str, Any] = {
        "tanggal": (tanggal or "").strip() or get_today_id_label()[1],
        "kategori": clean_kat,
        "sub_kategori": clean_sub,
        "no": (no or "").strip(),
        "aplikasi": clean_app,
        "nama_aktifitas": clean_act,
        "pic": (pic or "").strip(),
        "target": (target or "").strip(),
        "plan": (plan or "").strip(),
        "existing": (existing or "").strip(),
        "keterangan": (keterangan or "").strip(),
        "w2_maret": (w2_maret or "").strip(),
        "w3_maret": (w3_maret or "").strip(),
        "w4_maret": (w4_maret or "").strip(),
        "progress_7_april": (progress_7_april or "").strip(),
    }
    if is_edit:
        gas_data["rowNumber"] = r_num


    await _write_workspace("saveUptime", {"data": gas_data}, actor=user)

    return gas_data


async def delete_uptime_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete a row from 'Uptime Terstruktur' via Code.gs (`deleteUptime`)."""
    r_num = int(row_number or 0)
    clean_id = (item_id or "").strip()
    if r_num < 2 and not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace("deleteUptime", {"rowNumber": r_num}, actor=user)
    return True


async def save_uptime_subcategory_entry(
    user: dict[str, Any],
    *,
    mode: str = "create",
    kategori: str = "",
    sub_kategori: str = "",
    old_sub_kategori: str = "",
    aplikasi: str = "",
    nama_aktifitas: str = "",
    pic: str = "",
    target: str = "",
    plan: str = "",
    existing: str = "",
    keterangan: str = "",
) -> dict[str, str]:
    """Create or rename a Sub Kategori inside a Kategori via Code.gs (`saveUptimeSubCategory`)."""
    clean_mode = (mode or "create").strip().lower()
    clean_kat = (kategori or "").strip()
    clean_sub = (sub_kategori or "").strip()
    clean_old = (old_sub_kategori or "").strip()
    if not clean_kat or not clean_sub:
        raise ValueError("Kategori dan Nama Sub Kategori wajib diisi.")
    if clean_mode == "rename" and not clean_old:
        raise ValueError("Nama Sub Kategori lama wajib diketahui.")


    payload: dict[str, Any] = {
        "mode": clean_mode,
        "kategori": clean_kat,
        "sub_kategori": clean_sub,
        "old_sub_kategori": clean_old,
    }
    if clean_mode == "create" and ((aplikasi or "").strip() or (nama_aktifitas or "").strip()):
        payload["initialData"] = {
            "tanggal": get_today_id_label()[1],
            "aplikasi": (aplikasi or "").strip(),
            "nama_aktifitas": (nama_aktifitas or "").strip(),
            "pic": (pic or "").strip(),
            "target": (target or "").strip(),
            "plan": (plan or "").strip(),
            "existing": (existing or "").strip(),
            "keterangan": (keterangan or "").strip(),
        }

    await _write_workspace("saveUptimeSubCategory", payload, actor=user)

    return {"kategori": clean_kat, "sub_kategori": clean_sub}


async def delete_uptime_subcategory_entry(
    user: dict[str, Any],
    *,
    kategori: str = "",
    sub_kategori: str = "",
) -> bool:
    """Delete a Sub Kategori (and its rows) via Code.gs (`deleteUptimeSubCategory`)."""
    clean_kat = (kategori or "").strip()
    clean_sub = (sub_kategori or "").strip()
    if not clean_kat or not clean_sub:
        raise ValueError("Kategori dan Sub Kategori wajib diisi.")


    await _write_workspace(
        "deleteUptimeSubCategory",
        {"kategori": clean_kat, "sub_kategori": clean_sub},
        actor=user,
    )
    return True


async def save_catatan_uptime_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    tanggal: str = "",
    nama_catatan: str = "",
    link: str = "",
    link_url: str = "",
    isi_catatan: str = "",
) -> dict[str, Any]:
    """Create or update a row in 'catatan uptime' via Code.gs (`saveCatatanUptime`)."""
    clean_nama = (nama_catatan or "").strip()
    clean_isi = (isi_catatan or "").strip()
    if not clean_nama and not clean_isi:
        raise ValueError("Minimal isi Nama Catatan atau Isi Catatan.")

    r_num = int(row_number or 0)
    is_edit = r_num >= 2
    clean_url = _sanitize_http_url(link_url or link)
    gas_data: dict[str, Any] = {
        "tanggal": (tanggal or "").strip() or get_today_id_label()[1],
        "nama_catatan": clean_nama,
        "link": (link or "").strip() or clean_url,
        "link_url": clean_url,
        "isi_catatan": clean_isi,
    }
    if is_edit:
        gas_data["rowNumber"] = r_num


    await _write_workspace("saveCatatanUptime", {"data": gas_data}, actor=user)

    return gas_data


async def delete_catatan_uptime_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete a row from 'catatan uptime' via Code.gs (`deleteCatatanUptime`)."""
    r_num = int(row_number or 0)
    clean_id = (item_id or "").strip()
    if r_num < 2 and not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace("deleteCatatanUptime", {"rowNumber": r_num}, actor=user)
    return True


# ---------------------------------------------------------------------------
# Modul 10: Capacity Planning ('Capacity Planning')
# ---------------------------------------------------------------------------

CAPACITY_DEFAULT_APPS: list[str] = [
    "BNIdirect Cash",
    "BNIdirect Bisnis",
    "Ekosistem BNIdirect",
    "GB Online",
    "BNI Xpora",
]

_CAPACITY_APP_ALIASES: dict[str, str] = {
    "bnidirect cash": "BNIdirect Cash",
    "bni direct cash": "BNIdirect Cash",
    "bnidirect bisnis": "BNIdirect Bisnis",
    "bni direct bisnis": "BNIdirect Bisnis",
    "ekosistem bnidirect": "Ekosistem BNIdirect",
    "gb online": "GB Online",
    "bni xpora": "BNI Xpora",
    "xpora": "BNI Xpora",
}


def _canonical_capacity_app(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text:
        return "BNIdirect Cash"
    return _CAPACITY_APP_ALIASES.get(text.lower(), text)


def _normalize_capacity_date(raw: Any) -> tuple[str, str]:
    """Return `(iso_yyyy_mm_dd, display_mm_dd_yyyy)` for Capacity Planning dates."""
    s = str(raw or "").strip()
    if not s:
        return "", ""
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        yyyy, mm, dd = m_iso.groups()
        return f"{yyyy}-{mm}-{dd}", f"{mm}-{dd}-{yyyy}"
    m_mdy = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m_mdy:
        mm, dd, yyyy = m_mdy.groups()
        mm_i, dd_i = int(mm), int(dd)
        if 1 <= mm_i <= 12 and 1 <= dd_i <= 31:
            return f"{yyyy}-{mm_i:02d}-{dd_i:02d}", f"{mm_i:02d}-{dd_i:02d}-{yyyy}"
    return s, s


def _parse_capacity_size_bytes(raw: str) -> Optional[float]:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(ti|tb|t|gi|gb|g|mi|mb|m|ki|kb|k)?", raw.strip(), re.I)
    if not m:
        return None
    num = float(m.group(1).replace(",", "."))
    unit = (m.group(2) or "").lower()
    mult = {
        "ti": 1024.0 ** 4,
        "tb": 1024.0 ** 4,
        "t": 1024.0 ** 4,
        "gi": 1024.0 ** 3,
        "gb": 1024.0 ** 3,
        "g": 1024.0 ** 3,
        "mi": 1024.0 ** 2,
        "mb": 1024.0 ** 2,
        "m": 1024.0 ** 2,
        "ki": 1024.0,
        "kb": 1024.0,
        "k": 1024.0,
    }.get(unit, 1.0)
    return num * mult


def _compute_capacity_pct(size_str: str, usage_str: str) -> Optional[float]:
    u_lines = [ln.strip() for ln in str(usage_str or "").splitlines() if ln.strip()]
    s_lines = [ln.strip() for ln in str(size_str or "").splitlines() if ln.strip()]
    if not u_lines:
        return None

    best: Optional[float] = None
    for idx, u_part in enumerate(u_lines):
        pct_match = re.search(r"(\d+(?:[.,]\d+)?)\s*%", u_part)
        if pct_match:
            val = float(pct_match.group(1).replace(",", "."))
        else:
            s_part = s_lines[idx] if idx < len(s_lines) else (s_lines[0] if s_lines else "")
            u_num = _parse_capacity_size_bytes(u_part)
            s_num = _parse_capacity_size_bytes(s_part) if s_part else None
            if u_num is not None and s_num and s_num > 0:
                val = (u_num / s_num) * 100.0
            else:
                val = None
        if val is not None:
            val = max(0.0, min(100.0, round(val, 2)))
            if best is None or val > best:
                best = val
    return best


def _capacity_tone(pct: Optional[float]) -> str:
    if pct is None:
        return "neutral"
    if pct > 85.0:
        return "danger"
    if pct >= 70.0:
        return "warning"
    return "success"


def _normalize_capacity_server_row(raw_sv: dict[str, Any], default_row_num: int = 0) -> dict[str, Any]:
    st_size = str(raw_sv.get("storage_size") or "").strip()
    st_usage = str(raw_sv.get("storage_usage") or "").strip()
    cpu_size = str(raw_sv.get("cpu_size") or "").strip()
    cpu_usage = str(raw_sv.get("cpu_usage") or "").strip()
    mem_size = str(raw_sv.get("memory_size") or "").strip()
    mem_usage = str(raw_sv.get("memory_usage") or "").strip()

    st_pct = _compute_capacity_pct(st_size, st_usage)
    cpu_pct = _compute_capacity_pct("", cpu_usage)
    mem_pct = _compute_capacity_pct(mem_size, mem_usage)

    return {
        "rowNumber": int(raw_sv.get("rowNumber") or default_row_num or 0),
        "ip_address": str(raw_sv.get("ip_address") or "").strip(),
        "storage_size": st_size,
        "storage_usage": st_usage,
        "storage_pct": st_pct,
        "storage_tone": _capacity_tone(st_pct),
        "cpu_size": cpu_size,
        "cpu_usage": cpu_usage,
        "cpu_pct": cpu_pct,
        "cpu_tone": _capacity_tone(cpu_pct),
        "memory_size": mem_size,
        "memory_usage": mem_usage,
        "memory_pct": mem_pct,
        "memory_tone": _capacity_tone(mem_pct),
    }


def _normalize_capacity_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or 0)
    b_end = max(r_num, int(raw.get("blockEndRow") or r_num or 0))
    raw_no = raw.get("no")
    no_val = int(raw_no) if isinstance(raw_no, (int, float)) else (idx + 1)
    tgl_iso, tgl_disp = _normalize_capacity_date(raw.get("tanggal"))

    raw_servers = raw.get("servers")
    if isinstance(raw_servers, list) and len(raw_servers) > 0:
        servers = [_normalize_capacity_server_row(sv, default_row_num=r_num + i) for i, sv in enumerate(raw_servers)]
    else:
        servers = [_normalize_capacity_server_row(raw, default_row_num=r_num)]

    primary = servers[0]
    item_id = str(raw.get("id") or "").strip() or (f"cap:{r_num}" if r_num > 0 else f"cap-local:{idx + 1}")
    return {
        "id": item_id,
        "rowNumber": r_num,
        "blockEndRow": b_end,
        "no": no_val,
        "tanggal": tgl_iso,
        "tanggal_display": tgl_disp or "-",
        "aplikasi": _canonical_capacity_app(raw.get("aplikasi")),
        "user_id": str(raw.get("user_id") or "").strip(),
        "item": str(raw.get("item") or "").strip(),
        "volume": str(raw.get("volume") or "").strip(),
        "servers": servers,
        "ip_address": primary["ip_address"],
        "storage_size": primary["storage_size"],
        "storage_usage": primary["storage_usage"],
        "storage_pct": primary["storage_pct"],
        "storage_tone": primary["storage_tone"],
        "cpu_size": primary["cpu_size"],
        "cpu_usage": primary["cpu_usage"],
        "cpu_pct": primary["cpu_pct"],
        "cpu_tone": primary["cpu_tone"],
        "memory_size": primary["memory_size"],
        "memory_usage": primary["memory_usage"],
        "memory_pct": primary["memory_pct"],
        "memory_tone": primary["memory_tone"],
    }


def _format_pct_label(val: float) -> str:
    formatted = f"{round(val, 2):.2f}".rstrip("0").rstrip(".")
    return f"{formatted}%"


def _build_capacity_snapshot(tab_blocks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Compute average usage (Storage, CPU, Memory) from the latest period with valid metrics."""

    def _avg_metric(pct_key: str) -> dict[str, Any]:
        for blk in tab_blocks or []:
            servers = blk.get("servers") or []
            total_nodes = len(servers)
            vals = [float(sv[pct_key]) for sv in servers if sv.get(pct_key) is not None]
            if vals:
                avg_pct = sum(vals) / len(vals)
                tone = _capacity_tone(avg_pct)
                bar_width = round(max(4.0, min(100.0, avg_pct)), 1) if avg_pct > 0 else 0
                node_part = f"{len(vals)}/{total_nodes} node" if len(vals) < total_nodes else f"{len(vals)} node"
                date_disp = blk.get("tanggal_display") or "-"
                size_label = f"{node_part} · {date_disp}" if date_disp != "-" else node_part
                return {
                    "usage": _format_pct_label(avg_pct),
                    "size_label": size_label,
                    "pct": round(avg_pct, 2),
                    "bar_width": bar_width,
                    "tone": tone,
                }
        return {
            "usage": "-",
            "size_label": "Belum ada data",
            "pct": None,
            "bar_width": 0,
            "tone": "neutral",
        }

    return {
        "storage": _avg_metric("storage_pct"),
        "cpu": _avg_metric("cpu_pct"),
        "memory": _avg_metric("memory_pct"),
    }


async def _fetch_capacity_from_gas() -> Optional[dict[str, Any]]:
    settings = get_settings()
    if not settings.has_gas:
        return None
    cache_key = "workspace:capacity:all"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    res = await _call_gas("POST", "getCapacity", {})
    if res and res.get("ok"):
        cache.set(cache_key, res, ttl_seconds=settings.CACHE_TTL_ACTIVE)
        return res
    return None


def _group_raw_capacity_items(raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group already-grouped Code.gs blocks or legacy flat sub-rows (merged tanggal/user/item/volume)."""
    grouped: list[dict[str, Any]] = []
    current: Optional[dict[str, Any]] = None

    for raw in sorted(raw_items, key=lambda x: int(x.get("rowNumber") or 0)):
        if isinstance(raw.get("servers"), list):
            if current is not None:
                grouped.append(current)
                current = None
            grouped.append(raw)
            continue

        tgl = str(raw.get("tanggal") or "").strip()
        uid = str(raw.get("user_id") or "").strip()
        itm = str(raw.get("item") or "").strip()
        vol = str(raw.get("volume") or "").strip()
        r_num = int(raw.get("rowNumber") or 0)
        app_canon = _canonical_capacity_app(raw.get("aplikasi")).lower()

        sv_entry = {
            "rowNumber": r_num,
            "ip_address": str(raw.get("ip_address") or "").strip(),
            "storage_size": str(raw.get("storage_size") or "").strip(),
            "storage_usage": str(raw.get("storage_usage") or "").strip(),
            "cpu_size": str(raw.get("cpu_size") or "").strip(),
            "cpu_usage": str(raw.get("cpu_usage") or "").strip(),
            "memory_size": str(raw.get("memory_size") or "").strip(),
            "memory_usage": str(raw.get("memory_usage") or "").strip(),
        }

        same_app = current is not None and _canonical_capacity_app(current.get("aplikasi")).lower() == app_canon
        is_sub_row = same_app and not (tgl or uid or itm or vol)
        if is_sub_row and current is not None:
            current["servers"].append(sv_entry)
            current["blockEndRow"] = max(int(current.get("blockEndRow") or r_num), r_num)
        else:
            if current is not None:
                grouped.append(current)
            current = {
                **raw,
                "blockEndRow": max(r_num, int(raw.get("blockEndRow") or r_num)),
                "servers": [sv_entry],
            }

    if current is not None:
        grouped.append(current)
    return grouped


async def get_capacity_planning_page_data(
    *,
    app: str = "",
    query: str = "",
    page: int = 1,
    per_page: int = 25,
) -> dict[str, Any]:
    """Return Capacity Planning ('Capacity Planning') logs, dynamic app tabs, & 3 server snapshot cards."""
    raw_gas: Optional[dict[str, Any]] = None
    data_source = "unavailable"
    gas_needs_update = not get_settings().has_gas
    if get_settings().has_gas:
        try:
            raw_gas = await _fetch_capacity_from_gas()
            if raw_gas is not None:
                data_source = "gas"
            else:
                gas_needs_update = True
        except Exception:
            raw_gas = None
            gas_needs_update = True

    if raw_gas is not None:
        raw_items = list(raw_gas.get("items") or [])
        sheet_name = str(raw_gas.get("sheetName") or "Capacity Planning")
    else:
        raw_items = []
        sheet_name = "Capacity Planning"

    grouped_items = _group_raw_capacity_items(raw_items)
    all_items = [_normalize_capacity_row(r, idx) for idx, r in enumerate(grouped_items)]

    # Build ordered app tabs preserving Stitch core apps + any dynamic app from Google Sheets
    app_tabs: list[str] = []
    seen_apps: dict[str, str] = {}
    for base_app in CAPACITY_DEFAULT_APPS:
        low = base_app.lower()
        if low not in seen_apps:
            seen_apps[low] = base_app
            app_tabs.append(base_app)
    for row in all_items:
        a = row["aplikasi"]
        low = a.lower()
        if low not in seen_apps:
            seen_apps[low] = a
            app_tabs.append(a)

    # Sort descending by normalized ISO date, then rowNumber
    all_items.sort(key=lambda x: (x["tanggal"] if re.match(r"^\d{4}-\d{2}-\d{2}$", x["tanggal"]) else "0000-00-00", x["rowNumber"]), reverse=True)

    counts_by_app: dict[str, int] = {a: 0 for a in app_tabs}
    for row in all_items:
        canon = seen_apps.get(row["aplikasi"].lower(), row["aplikasi"])
        counts_by_app[canon] = counts_by_app.get(canon, 0) + 1

    req_app = (app or "").strip()
    active_app = ""
    if req_app:
        req_canon = _canonical_capacity_app(req_app)
        active_app = seen_apps.get(req_canon.lower(), req_canon)
        if active_app.lower() not in seen_apps:
            app_tabs.append(active_app)
            counts_by_app[active_app] = 0
    if not active_app:
        # Pick the first app tab that has data, else fallback to app_tabs[0]
        active_app = next((a for a in app_tabs if counts_by_app.get(a, 0) > 0), app_tabs[0] if app_tabs else "BNIdirect Cash")

    tab_items_all = [row for row in all_items if row["aplikasi"].lower() == active_app.lower()]
    snapshot = _build_capacity_snapshot(tab_items_all)

    q_low = (query or "").strip().lower()
    if q_low:
        def _row_matches(row: dict[str, Any]) -> bool:
            parts = [
                row["tanggal"],
                row["tanggal_display"],
                row["aplikasi"],
                row["user_id"],
                row["item"],
                row["volume"],
            ]
            for sv in row.get("servers") or []:
                parts.extend([
                    sv["ip_address"],
                    sv["storage_size"],
                    sv["storage_usage"],
                    sv["cpu_size"],
                    sv["cpu_usage"],
                    sv["memory_size"],
                    sv["memory_usage"],
                ])
            return q_low in " ".join(parts).lower()

        filtered_items = [row for row in tab_items_all if _row_matches(row)]
    else:
        filtered_items = tab_items_all

    per_page = max(1, min(5000, int(per_page or 25)))
    total_filtered = len(filtered_items)
    total_pages = max(1, math.ceil(total_filtered / per_page))
    safe_page = max(1, min(total_pages, int(page or 1)))
    start_idx = (safe_page - 1) * per_page
    paged_items = filtered_items[start_idx : start_idx + per_page]

    today_label, today_iso = get_today_id_label()
    return {
        "data_unavailable": raw_gas is None,
        "data_source": data_source,
        "gas_needs_update": gas_needs_update,
        "sheet_name": sheet_name,
        "today_label": today_label,
        "today_iso": today_iso,
        "today_display": _normalize_capacity_date(today_iso)[1],
        "app_tabs": app_tabs,
        "counts_by_app": counts_by_app,
        "active_app": active_app,
        "q": (query or "").strip(),
        "snapshot": snapshot,
        "rows": paged_items,
        "all_filtered_rows": filtered_items,
        "total_in_app": len(tab_items_all),
        "total_filtered": total_filtered,
        "page": safe_page,
        "per_page": per_page,
        "total_pages": total_pages,
        "start_index": start_idx + 1 if total_filtered > 0 else 0,
        "end_index": min(start_idx + len(paged_items), total_filtered),
    }


async def save_capacity_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    block_end_row: int = 0,
    item_id: str = "",
    tanggal: str = "",
    aplikasi: str = "",
    no: str = "",
    user_id: str = "",
    item: str = "",
    volume: str = "",
    servers: Optional[list[dict[str, Any]]] = None,
    ip_address: str = "",
    storage_size: str = "",
    storage_usage: str = "",
    cpu_size: str = "",
    cpu_usage: str = "",
    memory_size: str = "",
    memory_usage: str = "",
) -> dict[str, Any]:
    """Create or update a merged Capacity Planning block & server nodes via Code.gs (`saveCapacity`)."""
    clean_app = _canonical_capacity_app(aplikasi)
    if not (aplikasi or "").strip():
        raise ValueError("Nama Aplikasi wajib diisi.")

    tgl_iso, _ = _normalize_capacity_date(tanggal)
    clean_tgl = tgl_iso or get_today_id_label()[1]
    r_num = int(row_number or 0)
    b_end = max(r_num, int(block_end_row or r_num or 0))
    is_edit = r_num >= 2

    clean_servers: list[dict[str, Any]] = []
    if isinstance(servers, list) and len(servers) > 0:
        for sv in servers:
            if not isinstance(sv, dict):
                continue
            item_sv = {
                "ip_address": str(sv.get("ip_address") or "").strip(),
                "storage_size": str(sv.get("storage_size") or "").strip(),
                "storage_usage": str(sv.get("storage_usage") or "").strip(),
                "cpu_size": str(sv.get("cpu_size") or "").strip(),
                "cpu_usage": str(sv.get("cpu_usage") or "").strip(),
                "memory_size": str(sv.get("memory_size") or "").strip(),
                "memory_usage": str(sv.get("memory_usage") or "").strip(),
            }
            if any(item_sv.values()):
                clean_servers.append(item_sv)
    if not clean_servers:
        clean_servers = [
            {
                "ip_address": (ip_address or "").strip(),
                "storage_size": (storage_size or "").strip(),
                "storage_usage": (storage_usage or "").strip(),
                "cpu_size": (cpu_size or "").strip(),
                "cpu_usage": (cpu_usage or "").strip(),
                "memory_size": (memory_size or "").strip(),
                "memory_usage": (memory_usage or "").strip(),
            }
        ]

    primary = clean_servers[0]
    gas_data: dict[str, Any] = {
        "tanggal": clean_tgl,
        "aplikasi": clean_app,
        "no": (no or "").strip(),
        "user_id": (user_id or "").strip(),
        "item": (item or "").strip(),
        "volume": (volume or "").strip(),
        "servers": clean_servers,
        **primary,
    }
    if is_edit:
        gas_data["rowNumber"] = r_num
        gas_data["blockEndRow"] = b_end


    await _write_workspace("saveCapacity", {"data": gas_data}, actor=user)

    return gas_data


async def delete_capacity_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    block_end_row: int = 0,
    item_id: str = "",
) -> bool:
    """Delete a Capacity Planning merged block via Code.gs (`deleteCapacity`)."""
    r_num = int(row_number or 0)
    b_end = max(r_num, int(block_end_row or r_num or 0))
    clean_id = (item_id or "").strip()
    if r_num < 2 and not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteCapacity",
      {"rowNumber": r_num, "blockEndRow": b_end},
      actor=user,
    )
    return True


# ---------------------------------------------------------------------------
# Modul 11: Handover OTI ('Handover Terstruktur')
# ---------------------------------------------------------------------------

HANDOVER_JALUR_PRESETS: list[str] = [
    "Dokumen Handover aplikasi ke OTI (APP)",
    "Dokumen Handover aplikasi ke OTI (SVM)",
]


def _classify_handover_jalur(raw_jalur: str) -> tuple[str, str]:
    """Return `(short_track_code, display_badge)` for Dokumen Handover Aplikasi."""
    s = str(raw_jalur or "").strip()
    low = s.lower()
    if "(app)" in low or low == "app":
        return "APP", "Ke OTI (APP)"
    if "(svm)" in low or low == "svm":
        return "SVM", "Ke OTI (SVM)"
    return s, (s or "-")


def _normalize_handover_check(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    low = s.lower()
    if low in ("sudah", "yes", "done", "ok", "v", "✓", "true"):
        return "Sudah"
    if low in ("belum", "no", "not yet", "pending", "false"):
        return "Belum"
    return s


def _handover_progress_tone(progress: str, isp_ppo: str, app_svm: str) -> str:
    low = str(progress or "").strip().lower()
    if any(k in low for k in ("done", "signed", "archived", "verified", "cmdb", "selesai", "lengkap")):
        return "success"
    if any(k in low for k in ("menunggu", "revisi", "follow", "uji", "draft", "pending", "proses")):
        return "warning"
    if any(k in low for k in ("gagal", "batal", "reject", "blocker", "belum")):
        return "danger"
    if isp_ppo == "Sudah" and app_svm == "Sudah":
        return "success"
    if isp_ppo == "Belum" or app_svm == "Belum":
        return "warning"
    return "neutral"


def _normalize_handover_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or 0)
    raw_no = raw.get("no")
    no_val = int(raw_no) if isinstance(raw_no, (int, float)) else (idx + 1)

    app_name = str(raw.get("aplikasi") or "").strip()
    jalur = str(raw.get("dokumen_handover") or "").strip()
    jalur_code, jalur_short = _classify_handover_jalur(jalur)
    isp_ppo = _normalize_handover_check(raw.get("isp_ppo"))
    app_svm = _normalize_handover_check(raw.get("app_svm"))
    tgl_dis = str(raw.get("tgl_diserahkan") or "").strip()
    tgl_dit = str(raw.get("tgl_diterima") or "").strip()
    progress = str(raw.get("progress_7_april") or "").strip()

    item_id = str(raw.get("id") or "").strip() or (f"ho:{r_num}" if r_num > 0 else f"ho-local:{idx + 1}")
    return {
        "id": item_id,
        "rowNumber": r_num,
        "no": no_val,
        "aplikasi": app_name,
        "dokumen_handover": jalur,
        "jalur_code": jalur_code,
        "jalur_short": jalur_short,
        "nama_dokumen": str(raw.get("nama_dokumen") or "").strip(),
        "uic": str(raw.get("uic") or "").strip(),
        "isp_ppo": isp_ppo,
        "tgl_diserahkan": tgl_dis,
        "tgl_diserahkan_display": _format_id_display_date(tgl_dis) if tgl_dis else "—",
        "app_svm": app_svm,
        "tgl_diterima": tgl_dit,
        "tgl_diterima_display": _format_id_display_date(tgl_dit) if tgl_dit else "—",
        "keterangan": str(raw.get("keterangan") or "").strip(),
        "w4_maret": str(raw.get("w4_maret") or "").strip(),
        "progress_7_april": progress,
        "progress_tone": _handover_progress_tone(progress, isp_ppo, app_svm),
    }


async def _fetch_handover_from_gas() -> Optional[dict[str, Any]]:
    settings = get_settings()
    if not settings.has_gas:
        return None
    cache_key = "workspace:handover:all"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    res = await _call_gas("POST", "getHandover", {})
    if res and res.get("ok"):
        cache.set(cache_key, res, ttl_seconds=settings.CACHE_TTL_ACTIVE)
        return res
    return None


async def get_handover_oti_page_data(
    *,
    app: str = "Semua",
    jalur: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 30,
) -> dict[str, Any]:
    """Return Handover OTI ('Handover Terstruktur') document cards, 2 filters (Aplikasi, Jalur), & options."""
    raw_gas: Optional[dict[str, Any]] = None
    data_source = "unavailable"
    gas_needs_update = not get_settings().has_gas
    if get_settings().has_gas:
        try:
            raw_gas = await _fetch_handover_from_gas()
            if raw_gas is not None:
                data_source = "gas"
            else:
                gas_needs_update = True
        except Exception:
            raw_gas = None
            gas_needs_update = True

    if raw_gas is not None:
        raw_items = list(raw_gas.get("items") or [])
        sheet_name = str(raw_gas.get("sheetName") or "Handover Terstruktur")
    else:
        raw_items = []
        sheet_name = "Handover Terstruktur"

    all_rows = [_normalize_handover_row(r, idx) for idx, r in enumerate(raw_items)]

    # Distinct apps & jalurs preserving sheet order
    app_seen: dict[str, str] = {}
    app_options: list[str] = []
    uic_seen: dict[str, str] = {}
    uic_options: list[str] = []
    extra_jalur: list[str] = []
    extra_jalur_seen: set[str] = set()
    jalur_choices_seen: dict[str, str] = {p.lower(): p for p in HANDOVER_JALUR_PRESETS}
    jalur_choices: list[str] = list(HANDOVER_JALUR_PRESETS)

    for r in all_rows:
        if r["aplikasi"] and r["aplikasi"].lower() not in app_seen:
            app_seen[r["aplikasi"].lower()] = r["aplikasi"]
            app_options.append(r["aplikasi"])
        if r["uic"] and r["uic"].lower() not in uic_seen:
            uic_seen[r["uic"].lower()] = r["uic"]
            uic_options.append(r["uic"])
        if r["dokumen_handover"] and r["dokumen_handover"].lower() not in jalur_choices_seen:
            jalur_choices_seen[r["dokumen_handover"].lower()] = r["dokumen_handover"]
            jalur_choices.append(r["dokumen_handover"])
        if r["jalur_code"] and r["jalur_code"] not in ("APP", "SVM") and r["jalur_code"].lower() not in extra_jalur_seen:
            extra_jalur_seen.add(r["jalur_code"].lower())
            extra_jalur.append(r["jalur_code"])

    app_filters = ["Semua", *app_options]
    jalur_filters: list[tuple[str, str]] = [
        ("Semua", "Semua Jalur (APP & SVM)"),
        ("APP", "Ke OTI (APP)"),
        ("SVM", "Ke OTI (SVM)"),
    ]
    for ej in extra_jalur:
        jalur_filters.append((ej, ej))

    sel_app = (app or "Semua").strip() or "Semua"
    if sel_app.lower() != "semua":
        sel_app = app_seen.get(sel_app.lower(), sel_app)
    else:
        sel_app = "Semua"

    sel_jalur = (jalur or "Semua").strip() or "Semua"
    if sel_jalur.lower() == "semua":
        sel_jalur = "Semua"
    elif sel_jalur.upper() in ("APP", "SVM"):
        sel_jalur = sel_jalur.upper()

    q_low = (query or "").strip().lower()

    def _matches(row: dict[str, Any]) -> bool:
        if sel_app != "Semua" and row["aplikasi"].lower() != sel_app.lower():
            return False
        if sel_jalur != "Semua":
            if sel_jalur in ("APP", "SVM"):
                if row["jalur_code"] != sel_jalur:
                    return False
            elif sel_jalur.lower() not in row["dokumen_handover"].lower():
                return False
        if q_low:
            hay = " ".join(
                [
                    row["aplikasi"],
                    row["dokumen_handover"],
                    row["nama_dokumen"],
                    row["uic"],
                    row["isp_ppo"],
                    row["app_svm"],
                    row["keterangan"],
                    row["w4_maret"],
                    row["progress_7_april"],
                ]
            ).lower()
            if q_low not in hay:
                return False
        return True

    filtered_rows = [r for r in all_rows if _matches(r)]

    per_page = max(1, min(5000, int(per_page or 30)))
    total_filtered = len(filtered_rows)
    total_pages = max(1, math.ceil(total_filtered / per_page))
    safe_page = max(1, min(total_pages, int(page or 1)))
    start_idx = (safe_page - 1) * per_page
    paged_rows = filtered_rows[start_idx : start_idx + per_page]

    today_label, today_iso = get_today_id_label()
    return {
        "data_unavailable": raw_gas is None,
        "data_source": data_source,
        "gas_needs_update": gas_needs_update,
        "sheet_name": sheet_name,
        "today_label": today_label,
        "today_iso": today_iso,
        "filters": {
            "app": sel_app,
            "jalur": sel_jalur,
            "q": (query or "").strip(),
        },
        "app_filters": app_filters,
        "jalur_filters": jalur_filters,
        "app_options": app_options or ["GB Online", "BNIdirect Cash", "BNIdirect Bisnis", "Ekosistem BNIdirect", "BNI Xpora"],
        "uic_options": sorted(uic_options) or ["STI-QAO", "STI-IEA", "MTI/DGL"],
        "jalur_choices": jalur_choices,
        "rows": paged_rows,
        "all_filtered_rows": filtered_rows,
        "total_all": len(all_rows),
        "total_filtered": total_filtered,
        "page": safe_page,
        "per_page": per_page,
        "total_pages": total_pages,
        "start_index": start_idx + 1 if total_filtered > 0 else 0,
        "end_index": min(start_idx + len(paged_rows), total_filtered),
    }


async def save_handover_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    aplikasi: str = "",
    dokumen_handover: str = "",
    nama_dokumen: str = "",
    uic: str = "",
    isp_ppo: str = "",
    tgl_diserahkan: str = "",
    app_svm: str = "",
    tgl_diterima: str = "",
    keterangan: str = "",
    w4_maret: str = "",
    progress_7_april: str = "",
) -> dict[str, Any]:
    """Create or update a document checklist row in 'Handover Terstruktur' via Code.gs (`saveHandover`)."""
    clean_app = (aplikasi or "").strip()
    clean_doc = (nama_dokumen or "").strip()
    if not clean_app or not clean_doc:
        raise ValueError("Aplikasi dan Nama Dokumen wajib diisi.")

    isp_clean = _normalize_handover_check(isp_ppo)
    app_svm_clean = _normalize_handover_check(app_svm)
    today_iso = get_today_id_label()[1]
    dis_val = (tgl_diserahkan or "").strip() or (today_iso if isp_clean == "Sudah" else "")
    dit_val = (tgl_diterima or "").strip() or (today_iso if app_svm_clean == "Sudah" else "")

    r_num = int(row_number or 0)
    is_edit = r_num >= 2
    gas_data: dict[str, Any] = {
        "aplikasi": clean_app,
        "dokumen_handover": (dokumen_handover or "").strip() or HANDOVER_JALUR_PRESETS[0],
        "nama_dokumen": clean_doc,
        "uic": (uic or "").strip(),
        "isp_ppo": isp_clean,
        "tgl_diserahkan": dis_val,
        "app_svm": app_svm_clean,
        "tgl_diterima": dit_val,
        "keterangan": (keterangan or "").strip(),
        "w4_maret": (w4_maret or "").strip(),
        "progress_7_april": (progress_7_april or "").strip(),
    }
    if is_edit:
        gas_data["rowNumber"] = r_num


    await _write_workspace("saveHandover", {"data": gas_data}, actor=user)

    return gas_data


async def toggle_handover_status_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    field: str = "",
    value: str = "",
) -> dict[str, str]:
    """Quickly update ISP-PPO or APP/SVM verification status from a Handover OTI card."""
    clean_field = (field or "").strip()
    if clean_field not in ("isp_ppo", "app_svm"):
        raise ValueError("Field status handover tidak valid.")

    clean_val = _normalize_handover_check(value)
    r_num = int(row_number or 0)
    today_iso = get_today_id_label()[1]


    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
        "toggleHandoverStatus",
        {
            "rowNumber": r_num,
            "field": clean_field,
            "value": clean_val,
            "tanggal": today_iso,
        },
        actor=user,
    )

    return {"field": clean_field, "value": clean_val}


async def delete_handover_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete a checklist document row from 'Handover Terstruktur' via Code.gs (`deleteHandover`)."""
    r_num = int(row_number or 0)
    clean_id = (item_id or "").strip()
    if r_num < 2 and not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteHandover",
      {"rowNumber": r_num},
      actor=user,
    )
    return True

# ---------------------------------------------------------------------------
# Modul 12: OFI Log ('OFI')
# ---------------------------------------------------------------------------

OFI_STATUS_OPTIONS: list[str] = ["Open", "In Progress", "Closed"]


def _normalize_ofi_status(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return "Open"
    low = s.lower()
    if low in ("closed", "done", "selesai"):
        return "Closed"
    if low in ("in progress", "on progress", "ongoing", "proses"):
        return "In Progress"
    if low in ("open", "baru", "not yet"):
        return "Open"
    return s


def _ofi_status_tone(status: str) -> str:
    low = str(status or "").strip().lower()
    if low in ("closed", "done", "selesai"):
        return "success"
    if low in ("in progress", "on progress", "ongoing", "proses"):
        return "warning"
    if low in ("open", "baru", "not yet"):
        return "danger"
    return "neutral"


def _normalize_ofi_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    r_num = int(raw.get("rowNumber") or 0)
    raw_no = raw.get("no")
    no_val = int(raw_no) if isinstance(raw_no, (int, float)) else (str(raw_no).strip() if raw_no not in (None, "") else (idx + 1))
    tgl = str(raw.get("tanggal") or "").strip()
    status = _normalize_ofi_status(raw.get("status"))
    item_id = str(raw.get("id") or "").strip() or (f"ofi:{r_num}" if r_num > 0 else f"ofi-local:{idx + 1}")
    return {
        "id": item_id,
        "rowNumber": r_num,
        "no": no_val,
        "tanggal": tgl,
        "tanggal_display": _format_id_display_date(tgl) if tgl else "—",
        "year": _extract_optional_year(tgl),
        "opportunity_for_improvement": str(raw.get("opportunity_for_improvement") or "").strip(),
        "gap": str(raw.get("gap") or "").strip(),
        "improvement": str(raw.get("improvement") or "").strip(),
        "tujuan": str(raw.get("tujuan") or "").strip(),
        "pic": str(raw.get("pic") or "").strip(),
        "status": status,
        "status_tone": _ofi_status_tone(status),
        "keterangan": str(raw.get("keterangan") or "").strip(),
    }


async def _fetch_ofi_from_gas() -> Optional[dict[str, Any]]:
    settings = get_settings()
    if not settings.has_gas:
        return None
    cache_key = "workspace:ofi:all"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    res = await _call_gas("POST", "getOfi", {})
    if res and res.get("ok"):
        cache.set(cache_key, res, ttl_seconds=settings.CACHE_TTL_ACTIVE)
        return res
    return None


async def get_ofi_log_page_data(
    *,
    year: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 30,
) -> dict[str, Any]:
    """Return OFI Log ('OFI') rows, 2 filters (Status & Tahun), search, and pagination."""
    raw_gas: Optional[dict[str, Any]] = None
    data_source = "unavailable"
    gas_needs_update = not get_settings().has_gas
    if get_settings().has_gas:
        try:
            raw_gas = await _fetch_ofi_from_gas()
            if raw_gas is not None:
                data_source = "gas"
            else:
                gas_needs_update = True
        except Exception:
            raw_gas = None
            gas_needs_update = True

    if raw_gas is not None:
        raw_items = list(raw_gas.get("items") or [])
        sheet_name = str(raw_gas.get("sheetName") or "OFI")
        remote_pics = raw_gas.get("pics") or []
        remote_statuses = raw_gas.get("statuses") or []
    else:
        raw_items = []
        sheet_name = "OFI"
        remote_pics = []
        remote_statuses = []

    all_rows = [_normalize_ofi_row(r, idx) for idx, r in enumerate(raw_items)]

    found_years = {r["year"] for r in all_rows if r["year"]}
    for y in WORKSPACE_YEAR_OPTIONS:
        if y.isdigit():
            found_years.add(y)
    year_filters = ["Semua"] + sorted(found_years, reverse=True)

    status_options = _merge_ref_options(OFI_STATUS_OPTIONS, remote_statuses, all_rows, "status")
    status_filters = ["Semua"] + status_options
    pic_options = sorted(_merge_ref_options([], remote_pics, all_rows, "pic"), key=str.lower)

    sel_year = (year or "Semua").strip() or "Semua"
    if sel_year.lower() == "semua":
        sel_year = "Semua"
    sel_status = (status or "Semua").strip() or "Semua"
    if sel_status.lower() == "semua":
        sel_status = "Semua"
    q_low = (query or "").strip().lower()

    filtered_rows: list[dict[str, Any]] = []
    for r in all_rows:
        if sel_year != "Semua" and r["year"] != sel_year:
            continue
        if sel_status != "Semua" and r["status"].lower() != sel_status.lower():
            continue
        if q_low:
            hay = " ".join(
                [
                    str(r["no"]),
                    r["tanggal"],
                    r["tanggal_display"],
                    r["opportunity_for_improvement"],
                    r["gap"],
                    r["improvement"],
                    r["tujuan"],
                    r["pic"],
                    r["status"],
                    r["keterangan"],
                ]
            ).lower()
            if q_low not in hay:
                continue
        filtered_rows.append(r)

    per_page = max(1, min(5000, int(per_page or 30)))
    total_filtered = len(filtered_rows)
    total_pages = max(1, math.ceil(total_filtered / per_page))
    safe_page = max(1, min(total_pages, int(page or 1)))
    start_idx = (safe_page - 1) * per_page
    paged_rows = filtered_rows[start_idx : start_idx + per_page]

    today_label, today_iso = get_today_id_label()
    return {
        "data_unavailable": raw_gas is None,
        "data_source": data_source,
        "gas_needs_update": gas_needs_update,
        "sheet_name": sheet_name,
        "today_label": today_label,
        "today_iso": today_iso,
        "filters": {
            "year": sel_year,
            "status": sel_status,
            "q": (query or "").strip(),
        },
        "year_filters": year_filters,
        "status_filters": status_filters,
        "status_options": status_options,
        "pic_options": pic_options,
        "rows": paged_rows,
        "all_filtered_rows": filtered_rows,
        "total_all": len(all_rows),
        "total_filtered": total_filtered,
        "page": safe_page,
        "per_page": per_page,
        "total_pages": total_pages,
        "start_index": start_idx + 1 if total_filtered > 0 else 0,
        "end_index": min(start_idx + len(paged_rows), total_filtered),
    }


async def save_ofi_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    tanggal: str = "",
    opportunity_for_improvement: str = "",
    gap: str = "",
    improvement: str = "",
    tujuan: str = "",
    pic: str = "",
    status: str = "Open",
    keterangan: str = "",
) -> dict[str, Any]:
    """Create or update an OFI row in 'OFI' via Code.gs (`saveOfi`)."""
    clean_ofi = (opportunity_for_improvement or "").strip()
    clean_gap = (gap or "").strip()
    clean_imp = (improvement or "").strip()
    if not clean_ofi and not clean_gap and not clean_imp:
        raise ValueError("Minimal isi Opportunity For Improvement, Gap, atau Improvement.")

    r_num = int(row_number or 0)
    is_edit = r_num >= 2
    clean_tgl = (tanggal or "").strip() or get_today_id_label()[1]
    clean_status = _normalize_ofi_status(status)
    clean_pic = (pic or user.get("nama_lengkap") or user.get("username") or "").strip()

    gas_data: dict[str, Any] = {
        "tanggal": clean_tgl,
        "opportunity_for_improvement": clean_ofi,
        "gap": clean_gap,
        "improvement": clean_imp,
        "tujuan": (tujuan or "").strip(),
        "pic": clean_pic,
        "status": clean_status,
        "keterangan": (keterangan or "").strip(),
    }
    if is_edit:
        gas_data["rowNumber"] = r_num


    await _write_workspace("saveOfi", {"data": gas_data}, actor=user)

    return gas_data


async def toggle_ofi_status_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
    status: str = "Open",
) -> dict[str, str]:
    """Inline status update on an OFI row via Code.gs (`toggleOfiStatus`)."""
    r_num = int(row_number or 0)
    clean_status = _normalize_ofi_status(status)


    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
        "toggleOfiStatus",
        {"rowNumber": r_num, "status": clean_status},
        actor=user,
    )

    return {"status": clean_status}


async def delete_ofi_entry(
    user: dict[str, Any],
    *,
    row_number: int = 0,
    item_id: str = "",
) -> bool:
    """Delete an OFI row via Code.gs (`deleteOfi`)."""
    r_num = int(row_number or 0)
    clean_id = (item_id or "").strip()
    if r_num < 2 and not clean_id:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")

    if r_num < 2:
        raise HTTPException(400, "Identitas baris Google Sheets tidak valid.")
    await _write_workspace(
      "deleteOfi",
      {"rowNumber": r_num},
      actor=user,
    )
    return True

# ---------------------------------------------------------------------------
# Modul 13: User Management ('_Users' — Admin Only)
# ---------------------------------------------------------------------------

USER_ROLE_OPTIONS: list[str] = ["Admin", "Viewer"]
USER_STATUS_OPTIONS: list[str] = ["Active", "Inactive"]


def _normalize_user_role(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s == "admin":
        return "Admin"
    if s == "pic":
        return "PIC"
    return "Viewer"


def _normalize_user_status(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s == "active" or s == "aktif":
        return "Active"
    return "Inactive"


def _user_role_tone(role: str) -> str:
    return "primary" if role.lower() == "admin" else "slate"


def _user_status_tone(status: str) -> str:
    return "success" if status == "Active" else "warning"


def _normalize_user_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    uid = str(raw.get("user_id") or f"USR-{idx + 1:03d}").strip()
    uname = str(raw.get("username") or "").strip().lower()
    nama = str(raw.get("nama_lengkap") or uname or "-").strip()
    role = _normalize_user_role(raw.get("role"))
    status = _normalize_user_status(raw.get("status"))
    last_login = str(raw.get("last_login") or "").strip()
    return {
        "user_id": uid,
        "username": uname,
        "nama_lengkap": nama,
        "initials": (nama[:1] or uname[:1] or "U").upper(),
        "role": role,
        "role_tone": _user_role_tone(role),
        "status": status,
        "status_tone": _user_status_tone(status),
        "last_login": last_login or "—",
    }


async def get_users_page_data(
    actor: dict[str, Any],
    *,
    role: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 30,
) -> dict[str, Any]:
    """Return SQLite accounts with filters, search, and pagination."""
    data_source = "sqlite"
    all_rows = [_normalize_user_row(row, idx) for idx, row in enumerate(account_store.list_accounts())]

    sel_role = (role or "Semua").strip() or "Semua"
    if sel_role.lower() == "semua":
        sel_role = "Semua"
    sel_status = (status or "Semua").strip() or "Semua"
    if sel_status.lower() == "semua":
        sel_status = "Semua"
    q_low = (query or "").strip().lower()

    filtered_rows: list[dict[str, Any]] = []
    for r in all_rows:
        if sel_role != "Semua" and r["role"].lower() != sel_role.lower():
            continue
        if sel_status != "Semua" and r["status"].lower() != sel_status.lower():
            continue
        if q_low:
            hay = " ".join([r["user_id"], r["username"], r["nama_lengkap"], r["role"], r["status"]]).lower()
            if q_low not in hay:
                continue
        filtered_rows.append(r)

    per_page = max(1, min(5000, int(per_page or 30)))
    total_filtered = len(filtered_rows)
    total_pages = max(1, math.ceil(total_filtered / per_page))
    safe_page = max(1, min(total_pages, int(page or 1)))
    start_idx = (safe_page - 1) * per_page
    paged_rows = filtered_rows[start_idx : start_idx + per_page]

    today_label, today_iso = get_today_id_label()
    return {
        "data_source": data_source,
        "today_label": today_label,
        "today_iso": today_iso,
        "filters": {
            "role": sel_role,
            "status": sel_status,
            "q": (query or "").strip(),
        },
        "role_filters": ["Semua", *USER_ROLE_OPTIONS, "PIC"],
        "status_filters": ["Semua", *USER_STATUS_OPTIONS],
        "role_options": USER_ROLE_OPTIONS,
        "status_options": USER_STATUS_OPTIONS,
        "rows": paged_rows,
        "all_filtered_rows": filtered_rows,
        "total_all": len(all_rows),
        "total_filtered": total_filtered,
        "page": safe_page,
        "per_page": per_page,
        "total_pages": total_pages,
        "start_index": start_idx + 1 if total_filtered > 0 else 0,
        "end_index": min(start_idx + len(paged_rows), total_filtered),
    }


async def create_user_entry(
    actor: dict[str, Any],
    *,
    username: str,
    password: str,
    nama_lengkap: str,
    role: str = "Viewer",
    status: str = "Active",
) -> dict[str, Any]:

    """Create a new SQLite account."""
    clean_user = (username or "").strip().lower()
    clean_name = (nama_lengkap or "").strip()
    clean_pass = password or ""
    if not clean_user or not clean_name or not clean_pass:
        raise ValueError("Username, Nama Lengkap, dan Password wajib diisi.")
    if len(clean_pass) < 6:
        raise ValueError("Password minimal 6 karakter.")

    clean_role = _normalize_user_role(role)
    if clean_role not in USER_ROLE_OPTIONS:
        raise ValueError("Role akun baru harus Admin atau Viewer.")
    clean_status = _normalize_user_status(status)

    new_id = await asyncio.to_thread(
        account_store.create_account, actor["username"], clean_user, clean_pass,
        clean_name, clean_role, clean_status,
    )


    return {"user_id": new_id, "username": clean_user, "role": clean_role, "status": clean_status}


async def update_user_entry(
    actor: dict[str, Any],
    *,
    user_id: str,
    nama_lengkap: str = "",
    role: str = "",
    status: str = "",
    password: str = "",
) -> dict[str, Any]:
    """Update a SQLite account or reset its password."""
    clean_id = (user_id or "").strip()
    if not clean_id:
        raise ValueError("User ID wajib diisi.")

    is_self = clean_id == str(actor.get("user_id") or "").strip()
    user_data: dict[str, Any] = {"user_id": clean_id}

    if (nama_lengkap or "").strip():
        user_data["nama_lengkap"] = nama_lengkap.strip()
    if (role or "").strip():
        norm_role = _normalize_user_role(role)
        if is_self and norm_role != "Admin":
            raise ValueError("Anda tidak dapat menurunkan role Admin pada akun Anda sendiri.")
        user_data["role"] = norm_role
    if (status or "").strip():
        norm_status = _normalize_user_status(status)
        if is_self and norm_status != "Active":
            raise ValueError("Anda tidak dapat menonaktifkan akun Anda sendiri.")
        user_data["status"] = norm_status
    if password:
        if len(password) < 6:
            raise ValueError("Password baru minimal 6 karakter.")
        user_data["password"] = password

    await asyncio.to_thread(account_store.update_account, actor["username"], clean_id, user_data)
    user_data.pop("password", None)


    return user_data


async def delete_user_entry(
    actor: dict[str, Any],
    *,
    user_id: str,
) -> dict[str, str]:
    """Delete a SQLite account and revoke its sessions."""
    clean_id = (user_id or "").strip()
    if not clean_id:
        raise ValueError("User ID wajib diisi.")
    if clean_id == str(actor.get("user_id") or "").strip():
        raise ValueError("Anda tidak dapat menghapus akun Anda sendiri.")

    account_store.delete_account(actor["username"], clean_id)


    return {"user_id": clean_id}


# ---------------------------------------------------------------------------
# Modul 14: Audit Log ('_AuditLog' — Admin Only, Read-Only)
# ---------------------------------------------------------------------------


def _audit_action_tone(action: str) -> str:
    up = str(action or "").strip().upper()
    if "DELETE" in up:
        return "danger"
    if "CREATE" in up or "LOGIN" in up or "COMPLETE" in up:
        return "success"
    if "UPDATE" in up or "TOGGLE" in up or "SYNC" in up or "RENAME" in up:
        return "warning"
    return "slate"


def _normalize_audit_row(raw: dict[str, Any], idx: int = 0) -> dict[str, Any]:
    act = str(raw.get("action") or "").strip() or "-"
    return {
        "log_id": str(raw.get("log_id") or f"LOG-LOCAL-{idx + 1}").strip(),
        "timestamp": str(raw.get("timestamp") or "—").strip() or "—",
        "username": str(raw.get("username") or "—").strip() or "—",
        "action": act,
        "action_tone": _audit_action_tone(act),
        "target_sheet": str(raw.get("target_sheet") or "—").strip() or "—",
        "record_id": str(raw.get("record_id") or "—").strip() or "—",
        "summary_change": str(raw.get("summary_change") or "—").strip() or "—",
    }


async def get_audit_log_page_data(
    actor: dict[str, Any],
    *,
    action: str = "Semua",
    target_sheet: str = "Semua",
    query: str = "",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return persisted SQLite audit records and refresh the GAS operational history."""
    data_source = "sqlite"
    gas_needs_update = not get_settings().has_gas
    if get_settings().has_gas and not cache.get("workspace:audit_log:imported"):
        try:
            await import_gas_audit(_gas_actor(actor))
            cache.set("workspace:audit_log:imported", True, ttl_seconds=60)
        except (ValueError, httpx.HTTPError):
            gas_needs_update = True

    all_rows = [_normalize_audit_row(row, idx) for idx, row in enumerate(account_store.list_audit_logs())]

    action_filters = _collect_field_filter_options(all_rows, "action")
    sheet_filters = _collect_field_filter_options(all_rows, "target_sheet")

    sel_action = (action or "Semua").strip() or "Semua"
    if sel_action.lower() == "semua":
        sel_action = "Semua"
    sel_sheet = (target_sheet or "Semua").strip() or "Semua"
    if sel_sheet.lower() == "semua":
        sel_sheet = "Semua"
    q_low = (query or "").strip().lower()

    filtered_rows: list[dict[str, Any]] = []
    for r in all_rows:
        if sel_action != "Semua" and r["action"].lower() != sel_action.lower():
            continue
        if sel_sheet != "Semua" and r["target_sheet"].lower() != sel_sheet.lower():
            continue
        if q_low:
            hay = " ".join(
                [
                    r["log_id"],
                    r["timestamp"],
                    r["username"],
                    r["action"],
                    r["target_sheet"],
                    r["record_id"],
                    r["summary_change"],
                ]
            ).lower()
            if q_low not in hay:
                continue
        filtered_rows.append(r)

    per_page = max(1, min(5000, int(per_page or 50)))
    total_filtered = len(filtered_rows)
    total_pages = max(1, math.ceil(total_filtered / per_page))
    safe_page = max(1, min(total_pages, int(page or 1)))
    start_idx = (safe_page - 1) * per_page
    paged_rows = filtered_rows[start_idx : start_idx + per_page]

    today_label, today_iso = get_today_id_label()
    return {
        "data_source": data_source,
        "gas_needs_update": gas_needs_update,
        "today_label": today_label,
        "today_iso": today_iso,
        "filters": {
            "action": sel_action,
            "target_sheet": sel_sheet,
            "q": (query or "").strip(),
        },
        "action_filters": action_filters,
        "sheet_filters": sheet_filters,
        "rows": paged_rows,
        "all_filtered_rows": filtered_rows,
        "total_all": len(all_rows),
        "total_filtered": total_filtered,
        "page": safe_page,
        "per_page": per_page,
        "total_pages": total_pages,
        "start_index": start_idx + 1 if total_filtered > 0 else 0,
        "end_index": min(start_idx + len(paged_rows), total_filtered),
    }

