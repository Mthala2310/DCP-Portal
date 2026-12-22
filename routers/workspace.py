"""Protected internal team workspace routes (Layer 3 — 6 Menu Groups & 78 Sheets)."""

import io
import json
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.cache import cache
from core.config import BASE_DIR
from core.security import require_roles, require_user
from services.workspace_service import (
    sync_workspace_excel,
    ACTIVITY_MONTH_OPTIONS,
    ACTIVITY_TYPE_FILTERS,
    ANNUAL_RECAP_SHEETS,
    ANNUAL_RECAP_STATUSES,
    MEETING_NOTULEN_FILTERS,
    SR_IFM_DEDUP_FILTERS,
    SR_IFM_STAGE_TABS,
    SR_IFM_TABS,
    TICKET_SLA_SECTIONS,
    TICKET_STATUS_FILTERS,
    TICKET_STATUS_OPTIONS,
    TODO_CATEGORY_TABS,
    TODO_SHEET_CHOICES,
    TODO_STATUS_FILTER_OPTIONS,
    TODO_STATUS_OPTIONS,
    UPTIME_CATATAN_TAB_KEY,
    WORKSPACE_ACTIVITY_TYPES,
    WORKSPACE_SYSTEM_OPTIONS,
    WORKSPACE_TODO_CATEGORIES,
    WORKSPACE_YEAR_OPTIONS,
    can_edit_workspace,
    complete_workspace_todo,
    create_annual_recap_entry,
    create_workspace_activity,
    create_workspace_todo,
    delete_activity_log_entry,
    delete_ba_deployment_entry,
    delete_capacity_entry,
    delete_catatan_uptime_entry,
    delete_handover_entry,
    delete_meeting_entry,
    delete_referensi_sr_entry,
    delete_sr_ifm_entry,
    delete_ticket_or_sla_entry,
    delete_todo_entry,
    delete_uptime_entry,
    delete_uptime_subcategory_entry,
    get_activities_log_data,
    get_annual_recap_data,
    get_ba_deployment_page_data,
    get_capacity_planning_page_data,
    get_handover_oti_page_data,
    get_maximize_uptime_page_data,
    get_meetings_page_data,
    get_referensi_sr_page_data,
    get_sr_ifm_page_data,
    get_tickets_sla_page_data,
    get_todos_page_data,
    get_workspace_overview_data,
    is_admin,
    save_activity_log_entry,
    save_ba_deployment_entry,
    save_capacity_entry,
    save_catatan_uptime_entry,
    save_handover_entry,
    save_meeting_entry,
    save_referensi_sr_entry,
    save_sla_entry,
    save_sr_ifm_entry,
    save_ticket_entry,
    save_todo_entry,
    save_uptime_entry,
    save_uptime_subcategory_entry,
    sync_raw_sr_ifm,
    toggle_handover_status_entry,
    toggle_ticket_sla_status,
    update_todo_inline_status,
    delete_ofi_entry,
    get_ofi_log_page_data,
    save_ofi_entry,
    toggle_ofi_status_entry,
    create_user_entry,
    delete_user_entry,
    get_audit_log_page_data,
    get_users_page_data,
    update_user_entry,
)

router = APIRouter(prefix="/workspace", dependencies=[Depends(require_user)])
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

_MODULE_SPECS: dict[tuple[str, str], dict[str, str]] = {
    ("directory-notes", "aplikasi"): {
        "menu": "directory",
        "section": "Directory & Notes · Bab 7.5",
        "title": "List Aplikasi & Publikasi Portal",
        "description": "Inventori sistem utama dengan switch tampilkan di Portal Publik serta metadata PIC dan model dukungan.",
        "sheet_hint": "Sheet List Aplikasi",
    },
}


def _pic_suggestions(user: dict, values=()) -> list[str]:
    names = {str(v).strip() for v in values if str(v).strip() not in {"", "-", "Semua"}}
    own_name = str(user.get("nama_lengkap") or user.get("username") or "").strip()
    if own_name:
        names.add(own_name)
    return sorted(names, key=str.casefold)


def _ws_context(request: Request, user: dict, *, menu: str, extra: dict | None = None) -> dict:
    ctx = {
        "current_user": user,
        "can_edit": can_edit_workspace(user),
        "is_admin": is_admin(user),
        "is_public_portal": False,
        "is_workspace_mode": True,
        "active_nav": "workspace",
        "active_ws_menu": menu,
    }
    if extra:
        ctx.update(extra)
    return ctx


async def _render_overview_partial(
    request: Request,
    user: dict,
    *,
    year: str = "2026",
    todo_page: int = 1,
    act_page: int = 1,
    toast_message: str | None = None,
):
    ov = await get_workspace_overview_data(year=year, todo_page=todo_page, act_page=act_page)
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_overview_content.html",
        context={
            "ov": ov,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.post("/sync-excel")
async def sync_excel(user: dict = Depends(require_roles("Admin", "Viewer"))):
    result = await sync_workspace_excel(user)
    if not result.get("ok"):
        if result.get("status") == 409:
            raise HTTPException(409, "Proses lain masih berjalan. Coba lagi sebentar.")
        raise HTTPException(502, "Sync Excel belum terkonfirmasi. Periksa Audit Log atau hubungi Admin.")
    skipped = bool(result.get("skipped"))
    return {
        "skipped": skipped,
        "last_sync": result.get("last_sync"),
        "message": "Sync dilewati. Data sudah disinkronkan dalam 3 menit terakhir."
        if skipped else f"Sync Excel selesai. {result.get('syncedCount', 0)} tab diperbarui.",
    }


@router.post("/refresh-cache")
async def refresh_workspace_cache(
    request: Request,
    next_url: str = Form(default=""),
    user: dict = Depends(require_user),
):
    """Clear in-memory GAS cache and reload the current workspace view from Google Sheets."""
    cache.invalidate()
    candidate = (next_url or "").strip()
    if not candidate:
        parsed = urlparse(request.headers.get("referer", ""))
        if parsed.path.startswith("/workspace"):
            candidate = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    target = candidate if (candidate.startswith("/workspace") and not candidate.startswith("//")) else "/workspace"
    return RedirectResponse(url=target, status_code=303)


@router.get("", response_class=HTMLResponse)
async def workspace_overview(
    request: Request,
    year: str = Query(default="2026"),
    todo_page: int = Query(default=1, ge=1),
    act_page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Render Bab 7.1 Workspace Overview."""
    ov = await get_workspace_overview_data(year=year, todo_page=todo_page, act_page=act_page)
    return templates.TemplateResponse(
        request=request,
        name="workspace/overview.html",
        context=_ws_context(
            request,
            user,
            menu="overview",
            extra={
                "ov": ov,
                "year_options": WORKSPACE_YEAR_OPTIONS,
                "activity_types": WORKSPACE_ACTIVITY_TYPES,
                "system_options": WORKSPACE_SYSTEM_OPTIONS,
                "todo_categories": WORKSPACE_TODO_CATEGORIES,
                "pic_options": _pic_suggestions(user, (row.get("pic", "") for row in ov["todo_in_progress"])),
            },
        ),
    )


@router.get("/partials/overview", response_class=HTMLResponse)
async def partial_workspace_overview(
    request: Request,
    year: str = Query(default="2026"),
    todo_page: int = Query(default=1, ge=1),
    act_page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing KPI cards, bar chart, To-Do list, and feed by Year."""
    return await _render_overview_partial(request, user, year=year, todo_page=todo_page, act_page=act_page)


def _collect_downtime_dict(
    *,
    dt_xpora: int = 0,
    dt_gbonline: int = 0,
    dt_cxo: int = 0,
    dt_edc: int = 0,
    dt_dashboard_bg: int = 0,
    dt_bau: int = 0,
) -> dict[str, int]:
    return {
        "xpora": max(0, int(dt_xpora or 0)),
        "gbonline": max(0, int(dt_gbonline or 0)),
        "cxo": max(0, int(dt_cxo or 0)),
        "edc": max(0, int(dt_edc or 0)),
        "dashboard_bg": max(0, int(dt_dashboard_bg or 0)),
        "bau": max(0, int(dt_bau or 0)),
    }


@router.post("/quick-activity", response_class=HTMLResponse)
async def quick_add_activity(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    tanggal: str = Form(...),
    jenis: str = Form(default="Promosi CR"),
    sistem: str = Form(...),
    nama_aktifitas: str = Form(...),
    no_cr_ir: str = Form(default="-"),
    diskripsi: str = Form(default=""),
    uic: str = Form(default=""),
    keterangan: str = Form(default=""),
    status: str = Form(default="Done"),
    dt_xpora: int = Form(default=0),
    dt_gbonline: int = Form(default=0),
    dt_cxo: int = Form(default=0),
    dt_edc: int = Form(default=0),
    dt_dashboard_bg: int = Form(default=0),
    dt_bau: int = Form(default=0),
    year: str = Form(default="2026"),
):
    """Save quick activity entry via Slide-Over Drawer matching Code.gs columns."""
    downtime = _collect_downtime_dict(
        dt_xpora=dt_xpora,
        dt_gbonline=dt_gbonline,
        dt_cxo=dt_cxo,
        dt_edc=dt_edc,
        dt_dashboard_bg=dt_dashboard_bg,
        dt_bau=dt_bau,
    )
    await create_workspace_activity(
        user,
        tanggal=tanggal,
        jenis=jenis,
        sistem=sistem,
        nama_aktifitas=nama_aktifitas,
        no_cr_ir=no_cr_ir,
        diskripsi=diskripsi,
        uic=uic,
        keterangan=keterangan,
        status=status,
        downtime=downtime,
    )
    return await _render_overview_partial(
        request,
        user,
        year=year,
        toast_message="Aktivitas tersimpan ke Google Sheets",
    )


@router.post("/quick-todo", response_class=HTMLResponse)
async def quick_add_todo(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    kategori: str = Form(...),
    judul: str = Form(...),
    pic: str = Form(...),
    target: str = Form(default=""),
    keterangan: str = Form(default=""),
    year: str = Form(default="2026"),
):
    """Save quick To-Do item via Slide-Over Drawer and return updated Overview KPIs."""
    await create_workspace_todo(
        user,
        kategori=kategori,
        judul=judul,
        pic=pic,
        target=target,
        keterangan=keterangan,
    )
    return await _render_overview_partial(
        request,
        user,
        year=year,
        toast_message="To-Do tersimpan ke Google Sheets",
    )


@router.post("/todo/{todo_id}/complete", response_class=HTMLResponse)
async def quick_complete_todo(
    request: Request,
    todo_id: str,
    year: str = Query(default="2026"),
    todo_page: int = Query(default=1, ge=1),
    act_page: int = Query(default=1, ge=1),
    user: dict = Depends(require_roles("Admin", "PIC")),
):
    """Mark a To-Do item Done via HTMX and remove it from In-Progress panel."""
    ok = await complete_workspace_todo(user, todo_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Item To-Do tidak ditemukan")
    return await _render_overview_partial(
        request,
        user,
        year=year,
        todo_page=todo_page,
        act_page=act_page,
        toast_message="Status To-Do diperbarui ke Done",
    )


@router.post("/quick-sync-ifm", response_class=HTMLResponse)
async def quick_sync_ifm(
    request: Request,
    user: dict = Depends(require_roles("Admin")),
    year: str = Form(default="2026"),
):
    """Read the latest SR IFM counts from Google Sheets."""
    await sync_raw_sr_ifm(user, year=year)
    return await _render_overview_partial(
        request,
        user,
        year=year,
        toast_message="Data SR IFM terbaru berhasil dibaca",
    )


@router.get("/export/overview.xlsx")
async def export_overview_excel(user: dict = Depends(require_user)):
    """Download Overview summary activities & To-Dos as Excel (.xlsx) for all workspace roles."""
    ov = await get_workspace_overview_data()
    if ov.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = ["Tipe", "ID", "Kategori / Sistem", "Judul / Aktifitas", "UIC / PIC", "Tanggal / Target", "Status"]
    rows: list[list[object]] = []
    for act in ov["recent_activities"]:
        rows.append(["Aktivitas", act["id"], act["sistem"], act["nama_aktifitas"], act.get("uic", "-"), act["tanggal"], act["status"]])
    for td in ov["todo_in_progress"]:
        rows.append(["To-Do", td["id"], td["kategori"], td["judul"], td["pic"], td["target"], td["status"]])
    return _build_excel_response(headers, rows, "rekap_workspace_dcp.xlsx", sheet_title="Overview")


def _render_module_stub(request: Request, user: dict, group: str, slug: str):
    spec = _MODULE_SPECS.get((group, slug))
    if not spec:
        raise HTTPException(status_code=404, detail="Halaman Workspace tidak ditemukan")
    return templates.TemplateResponse(
        request=request,
        name="workspace/module_coming_soon.html",
        context=_ws_context(request, user, menu=spec["menu"], extra={"spec": spec}),
    )


async def _render_annual_recap_partial(
    request: Request,
    user: dict,
    *,
    year: str = "Semua",
    sheet: str = "Semua",
    status: str = "Semua",
    query: str = "",
    toast_message: str | None = None,
):
    recap = await get_annual_recap_data(year=year, sheet=sheet, status=status, query=query)
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_annual_recap_content.html",
        context={
            "recap": recap,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/annual-recap", response_class=HTMLResponse)
async def partial_annual_recap(
    request: Request,
    year: str = Query(default="Semua"),
    sheet: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing Annual Recap KPIs, table, and mobile cards."""
    return await _render_annual_recap_partial(request, user, year=year, sheet=sheet, status=status, query=q)


@router.get("/daily-work/annual-recap", response_class=HTMLResponse)
async def workspace_annual_recap(
    request: Request,
    year: str = Query(default="Semua"),
    sheet: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Render Bab 7.2.1 Daily Work — Annual Recap (Consolidated Project, MR, SR, IR, Join 2023)."""
    recap = await get_annual_recap_data(year=year, sheet=sheet, status=status, query=q)
    return templates.TemplateResponse(
        request=request,
        name="workspace/annual_recap.html",
        context=_ws_context(
            request,
            user,
            menu="daily",
            extra={
                "recap": recap,
                "year_options": WORKSPACE_YEAR_OPTIONS,
                "sheet_options": ANNUAL_RECAP_SHEETS,
                "status_options": ANNUAL_RECAP_STATUSES,
                "system_options": WORKSPACE_SYSTEM_OPTIONS,
                "pic_options": _pic_suggestions(user, (row.get("uic", "") for row in recap["items"])),
            },
        ),
    )


@router.post("/daily-work/annual-recap", response_class=HTMLResponse)
async def add_annual_recap_entry(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    tanggal: str = Form(...),
    sheet_name: str = Form(default="Project"),
    sistem: str = Form(...),
    no_cr_ir: str = Form(...),
    nama_aktifitas: str = Form(...),
    diskripsi: str = Form(default=""),
    uic: str = Form(default=""),
    keterangan: str = Form(default=""),
    status: str = Form(default="Done"),
    dt_xpora: int = Form(default=0),
    dt_gbonline: int = Form(default=0),
    dt_cxo: int = Form(default=0),
    dt_edc: int = Form(default=0),
    dt_dashboard_bg: int = Form(default=0),
    dt_bau: int = Form(default=0),
    active_year: str = Form(default="Semua"),
    active_sheet: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
):
    """Append a new record matching Code.gs columns and return updated HTMX partial."""
    downtime = _collect_downtime_dict(
        dt_xpora=dt_xpora,
        dt_gbonline=dt_gbonline,
        dt_cxo=dt_cxo,
        dt_edc=dt_edc,
        dt_dashboard_bg=dt_dashboard_bg,
        dt_bau=dt_bau,
    )
    await create_annual_recap_entry(
        user,
        tanggal=tanggal,
        sheet_name=sheet_name,
        sistem=sistem,
        no_cr_ir=no_cr_ir,
        nama_aktifitas=nama_aktifitas,
        diskripsi=diskripsi,
        uic=uic,
        keterangan=keterangan,
        status=status,
        downtime=downtime,
    )
    return await _render_annual_recap_partial(
        request,
        user,
        year=active_year,
        sheet=active_sheet,
        status=active_status,
        query=active_q,
        toast_message="Entri Annual Recap tersimpan ke Google Sheets",
    )


def _build_excel_response(
    headers: list[str],
    rows: list[list[object]],
    filename: str,
    *,
    sheet_title: str = "Data",
) -> Response:
    wb = Workbook()
    ws = wb.active
    clean_title = "".join(ch for ch in sheet_title if ch not in r':\/?*[]').strip()[:31] or "Data"
    ws.title = clean_title

    header_fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="111827")
    header_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    body_align = Alignment(horizontal="left", vertical="top", wrap_text=True)
    thin_border = Border(bottom=Side(style="thin", color="E5E7EB"))

    col_widths = [max(len(str(h)) + 4, 8) for h in headers]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align
    ws.row_dimensions[1].height = 24

    for r_offset, row_vals in enumerate(rows, start=2):
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r_offset, column=c_idx)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cell.value = val
                cell_len = len(str(val))
            else:
                txt = "" if val is None else str(val)
                cell.value = txt
                if txt.startswith(("=", "@")):
                    cell.data_type = "s"
                cell_len = max((len(line) for line in txt.splitlines()), default=1)
            cell.font = body_font
            cell.alignment = body_align
            cell.border = thin_border
            if c_idx - 1 < len(col_widths):
                col_widths[c_idx - 1] = min(48, max(col_widths[c_idx - 1], cell_len + 3))

    for idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _build_activity_excel_response(items: list[dict], filename: str, *, sheet_title: str = "Aktivitas") -> Response:
    headers = [
        "No",
        "Sheet",
        "Tanggal",
        "Sistem",
        "Nama Aktifitas",
        "No. CR/IR",
        "Diskripsi",
        "UIC",
        "Keterangan",
        "Status",
        "Xpora (sec)",
        "GB Online (sec)",
        "CXO (sec)",
        "EDC (sec)",
        "Dashboard BG (sec)",
        "BAU (sec)",
        "Downtime Total (sec)",
    ]
    rows: list[list[object]] = []
    for idx, item in enumerate(items, start=1):
        dt = item.get("downtime") or {}
        rows.append([
            idx,
            item["sheet_label"],
            item["tanggal"],
            item["sistem"],
            item["nama_aktifitas"],
            item["no_cr_ir"],
            item["diskripsi"],
            item["uic"],
            item["keterangan"],
            item["status"],
            dt.get("xpora", 0),
            dt.get("gbonline", 0),
            dt.get("cxo", 0),
            dt.get("edc", 0),
            dt.get("dashboard_bg", 0),
            dt.get("bau", 0),
            item.get("downtime_total", 0),
        ])
    return _build_excel_response(headers, rows, filename, sheet_title=sheet_title)


@router.get("/daily-work/annual-recap/export.xlsx")
async def export_annual_recap_excel(
    year: str = Query(default="Semua"),
    sheet: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered Annual Recap entries as Excel (.xlsx) matching Code.gs columns."""
    recap = await get_annual_recap_data(year=year, sheet=sheet, status=status, query=q)
    if recap.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    safe_year = recap["selected_year"].lower().replace(" ", "-")
    safe_sheet = recap["selected_sheet"].lower().replace(" ", "-")
    return _build_activity_excel_response(
        recap["items"],
        f"dcp-annual-recap-{safe_year}-{safe_sheet}.xlsx",
        sheet_title="Annual Recap",
    )


async def _render_activities_partial(
    request: Request,
    user: dict,
    *,
    year: str = "2026",
    month: str = "Semua",
    jenis: str = "Semua",
    sistem: str = "Semua",
    uic: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    act = await get_activities_log_data(
        year=year,
        month=month,
        jenis=jenis,
        sistem=sistem,
        uic=uic,
        status=status,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_activities_content.html",
        context={
            "act": act,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/activities", response_class=HTMLResponse)
async def partial_activities(
    request: Request,
    year: str = Query(default="2026"),
    month: str = Query(default="Semua"),
    jenis: str = Query(default="Semua"),
    sistem: str = Query(default="Semua"),
    uic: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing Activity & Deployment KPIs, active filter chips, table, and cards."""
    return await _render_activities_partial(
        request,
        user,
        year=year,
        month=month,
        jenis=jenis,
        sistem=sistem,
        uic=uic,
        status=status,
        query=q,
        page=page,
    )


@router.get("/daily-work/activities", response_class=HTMLResponse)
async def workspace_activities(
    request: Request,
    year: str = Query(default="2026"),
    month: str = Query(default="Semua"),
    jenis: str = Query(default="Semua"),
    sistem: str = Query(default="Semua"),
    uic: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Render Bab 7.2.2 Daily Work — Activity & Deployment Log (35+ Monthly Sheets)."""
    act = await get_activities_log_data(
        year=year,
        month=month,
        jenis=jenis,
        sistem=sistem,
        uic=uic,
        status=status,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/activities.html",
        context=_ws_context(
            request,
            user,
            menu="daily",
            extra={
                "act": act,
                "year_options": WORKSPACE_YEAR_OPTIONS,
                "month_options": ACTIVITY_MONTH_OPTIONS,
                "jenis_options": ACTIVITY_TYPE_FILTERS,
                "status_options": ANNUAL_RECAP_STATUSES,
                "system_options": WORKSPACE_SYSTEM_OPTIONS,
                "pic_options": _pic_suggestions(user, act["uic_filter_options"]),
            },
        ),
    )


@router.post("/daily-work/activities", response_class=HTMLResponse)
async def save_activity_entry_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    tanggal: str = Form(...),
    sistem: str = Form(...),
    no_cr_ir: str = Form(default="-"),
    nama_aktifitas: str = Form(...),
    diskripsi: str = Form(default=""),
    uic: str = Form(default=""),
    keterangan: str = Form(default=""),
    status: str = Form(default="Done"),
    dt_xpora: int = Form(default=0),
    dt_gbonline: int = Form(default=0),
    dt_cxo: int = Form(default=0),
    dt_edc: int = Form(default=0),
    dt_dashboard_bg: int = Form(default=0),
    dt_bau: int = Form(default=0),
    sheet_name: str = Form(default=""),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_year: str = Form(default="2026"),
    active_month: str = Form(default="Semua"),
    active_jenis: str = Form(default="Semua"),
    active_sistem: str = Form(default="Semua"),
    active_uic: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a monthly Activity entry via Code.gs (`saveActivity`)."""
    downtime = _collect_downtime_dict(
        dt_xpora=dt_xpora,
        dt_gbonline=dt_gbonline,
        dt_cxo=dt_cxo,
        dt_edc=dt_edc,
        dt_dashboard_bg=dt_dashboard_bg,
        dt_bau=dt_bau,
    )
    is_edit = bool(sheet_name.strip() and int(row_number or 0) >= 2)
    await save_activity_log_entry(
        user,
        tanggal=tanggal,
        sistem=sistem,
        nama_aktifitas=nama_aktifitas,
        no_cr_ir=no_cr_ir,
        diskripsi=diskripsi,
        uic=uic,
        keterangan=keterangan,
        status=status,
        downtime=downtime,
        sheet_name=sheet_name,
        row_number=row_number,
        item_id=item_id,
    )
    return await _render_activities_partial(
        request,
        user,
        year=active_year,
        month=active_month,
        jenis=active_jenis,
        sistem=active_sistem,
        uic=active_uic,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message="Perubahan aktivitas tersimpan ke Google Sheets" if is_edit else "Aktivitas baru tersimpan ke Google Sheets",
    )


@router.post("/daily-work/activities/delete", response_class=HTMLResponse)
async def delete_activity_entry_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    sheet_name: str = Form(default=""),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_year: str = Form(default="2026"),
    active_month: str = Form(default="Semua"),
    active_jenis: str = Form(default="Semua"),
    active_sistem: str = Form(default="Semua"),
    active_uic: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a monthly Activity row via Code.gs (`deleteActivity`)."""
    await delete_activity_log_entry(
        user,
        sheet_name=sheet_name,
        row_number=row_number,
        item_id=item_id,
    )
    return await _render_activities_partial(
        request,
        user,
        year=active_year,
        month=active_month,
        jenis=active_jenis,
        sistem=active_sistem,
        uic=active_uic,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message="Baris aktivitas berhasil dihapus",
    )


@router.get("/daily-work/activities/export.xlsx")
async def export_activities_excel(
    year: str = Query(default="2026"),
    month: str = Query(default="Semua"),
    jenis: str = Query(default="Semua"),
    sistem: str = Query(default="Semua"),
    uic: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered Activity & Deployment rows as Excel (.xlsx) matching Code.gs columns."""
    act = await get_activities_log_data(
        year=year,
        month=month,
        jenis=jenis,
        sistem=sistem,
        uic=uic,
        status=status,
        query=q,
        page=1,
        per_page=5000,
    )
    if act.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    safe_year = act["selected_year"].lower().replace(" ", "-")
    safe_month = act["selected_month"].lower().replace(" ", "-")
    return _build_activity_excel_response(
        act["all_items"],
        f"dcp-activities-{safe_year}-{safe_month}.xlsx",
        sheet_title="Activity Log",
    )


async def _render_todos_partial(
    request: Request,
    user: dict,
    *,
    year: str = "2026",
    category: str = "Semua",
    status: str = "Semua",
    pic: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    todo = await get_todos_page_data(
        year=year,
        category=category,
        status=status,
        pic=pic,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_todo_content.html",
        context={
            "todo": todo,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
            "status_options": TODO_STATUS_OPTIONS,
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/todo", response_class=HTMLResponse)
async def partial_todos(
    request: Request,
    year: str = Query(default="2026"),
    category: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing Sticky Auto In-Progress panel, To-Do KPIs, table, and cards."""
    return await _render_todos_partial(
        request,
        user,
        year=year,
        category=category,
        status=status,
        pic=pic,
        query=q,
        page=page,
    )


@router.get("/daily-work/todo", response_class=HTMLResponse)
async def workspace_todos(
    request: Request,
    year: str = Query(default="2026"),
    category: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Render Bab 7.2.3 Daily Work — To-Do List Multi-Aplikasi."""
    todo = await get_todos_page_data(
        year=year,
        category=category,
        status=status,
        pic=pic,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/todo.html",
        context=_ws_context(
            request,
            user,
            menu="daily",
            extra={
                "todo": todo,
                "year_options": WORKSPACE_YEAR_OPTIONS,
                "category_tabs": TODO_CATEGORY_TABS,
                "sheet_choices": TODO_SHEET_CHOICES,
                "status_options": TODO_STATUS_OPTIONS,
                "status_filter_options": TODO_STATUS_FILTER_OPTIONS,
                "pic_options": _pic_suggestions(user, todo["pic_filter_options"]),
            },
        ),
    )


@router.post("/daily-work/todo", response_class=HTMLResponse)
async def save_todo_entry_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    item_id: str = Form(default=""),
    category: str = Form(default="To Do"),
    tanggal: str = Form(default=""),
    nama_aktifitas: str = Form(...),
    status: str = Form(default="In Progress"),
    tanggal_done: str = Form(default=""),
    pic: str = Form(default=""),
    keterangan: str = Form(default=""),
    active_year: str = Form(default="2026"),
    active_category: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a To-Do row in the matching category sheet via Code.gs (`saveToDo`)."""
    is_edit = bool(item_id.strip())
    await save_todo_entry(
        user,
        category=category,
        tanggal=tanggal,
        nama_aktifitas=nama_aktifitas,
        status=status,
        tanggal_done=tanggal_done,
        pic=pic,
        keterangan=keterangan,
        item_id=item_id,
    )
    return await _render_todos_partial(
        request,
        user,
        year=active_year,
        category=active_category,
        status=active_status,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message="Perubahan To-Do tersimpan ke Google Sheets" if is_edit else "To-Do baru tersimpan ke Google Sheets",
    )


@router.post("/daily-work/todo/status", response_class=HTMLResponse)
async def update_todo_status_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    item_id: str = Form(...),
    status: str = Form(...),
    active_year: str = Form(default="2026"),
    active_category: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Quick-update only Status (+ auto Tanggal Done) using Code.gs inlineField='status'."""
    await update_todo_inline_status(user, item_id=item_id, status=status)
    return await _render_todos_partial(
        request,
        user,
        year=active_year,
        category=active_category,
        status=active_status,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message=f"Status To-Do diperbarui ke {status}",
    )


@router.post("/daily-work/todo/delete", response_class=HTMLResponse)
async def delete_todo_entry_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    item_id: str = Form(...),
    active_year: str = Form(default="2026"),
    active_category: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a To-Do row via Code.gs (`deleteToDo`)."""
    await delete_todo_entry(user, item_id=item_id)
    return await _render_todos_partial(
        request,
        user,
        year=active_year,
        category=active_category,
        status=active_status,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message="Item To-Do berhasil dihapus",
    )


@router.get("/daily-work/todo/export.xlsx")
async def export_todos_excel(
    year: str = Query(default="2026"),
    category: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered To-Do List rows as Excel (.xlsx) matching Code.gs columns."""
    todo = await get_todos_page_data(
        year=year,
        category=category,
        status=status,
        pic=pic,
        query=q,
        page=1,
        per_page=5000,
    )
    if todo.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = [
        "No",
        "Kategori Sheet",
        "Tahun",
        "Tanggal",
        "Nama Aktifitas",
        "Status",
        "Tanggal Done",
        "PIC",
        "Keterangan",
    ]
    rows: list[list[object]] = [
        [
            idx,
            item["category_sheet"],
            item["year"],
            item["tanggal"],
            item["nama_aktifitas"],
            item["status"],
            item["tanggal_done"] or "-",
            item["pic"],
            item["keterangan"],
        ]
        for idx, item in enumerate(todo["all_items"], start=1)
    ]
    safe_year = todo["selected_year"].lower().replace(" ", "-")
    safe_cat = todo["selected_category"].lower().replace(" ", "-")
    return _build_excel_response(
        headers,
        rows,
        f"dcp-todo-{safe_year}-{safe_cat}.xlsx",
        sheet_title="To-Do List",
    )


async def _render_meetings_partial(
    request: Request,
    user: dict,
    *,
    year: str = "Semua",
    notulen: str = "Semua",
    pic: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    meetings = await get_meetings_page_data(
        year=year,
        notulen=notulen,
        pic=pic,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_meetings_content.html",
        context={
            "mt": meetings,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/meetings", response_class=HTMLResponse)
async def partial_meetings(
    request: Request,
    year: str = Query(default="Semua"),
    notulen: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing List Meeting table & mobile cards."""
    return await _render_meetings_partial(
        request,
        user,
        year=year,
        notulen=notulen,
        pic=pic,
        query=q,
        page=page,
    )


@router.get("/daily-work/meetings", response_class=HTMLResponse)
async def workspace_meetings(
    request: Request,
    year: str = Query(default="Semua"),
    notulen: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Render Bab 7.2.4 Daily Work — List Meeting & Notulensi (without top KPI section)."""
    meetings = await get_meetings_page_data(
        year=year,
        notulen=notulen,
        pic=pic,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/meetings.html",
        context=_ws_context(
            request,
            user,
            menu="daily",
            extra={
                "mt": meetings,
                "year_options": WORKSPACE_YEAR_OPTIONS,
                "notulen_options": MEETING_NOTULEN_FILTERS,
                "pic_options": _pic_suggestions(user, meetings["pic_filter_options"]),
            },
        ),
    )


@router.post("/daily-work/meetings", response_class=HTMLResponse)
async def save_meeting_entry_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    item_id: str = Form(default=""),
    row_number: int = Form(default=0),
    tanggal: str = Form(default=""),
    waktu: str = Form(default=""),
    nama_aktifitas: str = Form(...),
    update_hasil: str = Form(default=""),
    pic: str = Form(default=""),
    keterangan: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_notulen: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a Meeting row via Code.gs (`saveMeeting`)."""
    is_edit = int(row_number or 0) >= 3 or bool(item_id.strip())
    await save_meeting_entry(
        user,
        tanggal=tanggal,
        waktu=waktu,
        nama_aktifitas=nama_aktifitas,
        update_hasil=update_hasil,
        pic=pic,
        keterangan=keterangan,
        row_number=row_number,
        item_id=item_id,
    )
    return await _render_meetings_partial(
        request,
        user,
        year=active_year,
        notulen=active_notulen,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message="Notulensi meeting diperbarui ke Google Sheets" if is_edit else "Agenda meeting baru tersimpan ke Google Sheets",
    )


@router.post("/daily-work/meetings/delete", response_class=HTMLResponse)
async def delete_meeting_entry_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_notulen: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a Meeting row via Code.gs (`deleteMeeting`)."""
    await delete_meeting_entry(user, row_number=row_number, item_id=item_id)
    return await _render_meetings_partial(
        request,
        user,
        year=active_year,
        notulen=active_notulen,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message="Agenda meeting berhasil dihapus",
    )


@router.get("/daily-work/meetings/export.xlsx")
async def export_meetings_excel(
    year: str = Query(default="Semua"),
    notulen: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered List Meeting rows as Excel (.xlsx) matching Code.gs columns."""
    meetings = await get_meetings_page_data(
        year=year,
        notulen=notulen,
        pic=pic,
        query=q,
        page=1,
        per_page=5000,
    )
    if meetings.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = [
        "No",
        "Tanggal",
        "Waktu",
        "Nama Aktifitas",
        "Update Hasil",
        "PIC",
        "Keterangan",
    ]
    rows: list[list[object]] = [
        [
            idx,
            item["tanggal"],
            item["waktu"],
            item["nama_aktifitas"],
            item["update_hasil"] or "-",
            item["pic"],
            item["keterangan"],
        ]
        for idx, item in enumerate(meetings["all_items"], start=1)
    ]
    safe_year = meetings["selected_year"].lower().replace(" ", "-")
    return _build_excel_response(
        headers,
        rows,
        f"dcp-meetings-{safe_year}.xlsx",
        sheet_title="List Meeting",
    )


async def _render_tickets_sla_partial(
    request: Request,
    user: dict,
    *,
    section: str = "ticket",
    year: str = "Semua",
    status: str = "Semua",
    pic: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    ts = await get_tickets_sla_page_data(
        section=section,
        year=year,
        status=status,
        pic=pic,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_tickets_sla_content.html",
        context={
            "ts": ts,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
            "status_options": TICKET_STATUS_OPTIONS,
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/tickets-sla", response_class=HTMLResponse)
async def partial_tickets_sla(
    request: Request,
    section: str = Query(default="ticket"),
    year: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing dual-section List Ticket / SLA BNIDirect table and cards."""
    return await _render_tickets_sla_partial(
        request,
        user,
        section=section,
        year=year,
        status=status,
        pic=pic,
        query=q,
        page=page,
    )


@router.get("/daily-work/tickets-sla", response_class=HTMLResponse)
async def workspace_tickets_sla(
    request: Request,
    section: str = Query(default="ticket"),
    year: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Render Bab 7.2.5 Daily Work — List Ticket & SLA BNIDirect (without top KPI section)."""
    ts = await get_tickets_sla_page_data(
        section=section,
        year=year,
        status=status,
        pic=pic,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/tickets_sla.html",
        context=_ws_context(
            request,
            user,
            menu="daily",
            extra={
                "ts": ts,
                "section_tabs": TICKET_SLA_SECTIONS,
                "year_options": WORKSPACE_YEAR_OPTIONS,
                "status_options": TICKET_STATUS_OPTIONS,
                "status_filters": TICKET_STATUS_FILTERS,
                "system_options": WORKSPACE_SYSTEM_OPTIONS,
                "pic_options": _pic_suggestions(user, ts["pic_filter_options"]),
            },
        ),
    )


@router.post("/daily-work/tickets-sla/ticket", response_class=HTMLResponse)
async def save_ticket_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    item_id: str = Form(default=""),
    row_number: int = Form(default=0),
    no_ticket: str = Form(default=""),
    tanggal_assign: str = Form(default=""),
    tanggal_closed: str = Form(default=""),
    nama_aktifitas: str = Form(...),
    layanan: str = Form(default=""),
    status: str = Form(default="In Progress"),
    pic: str = Form(default=""),
    keterangan: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a List Ticket row via Code.gs (`saveTicket`)."""
    is_edit = int(row_number or 0) >= 2 or bool(item_id.strip())
    await save_ticket_entry(
        user,
        no_ticket=no_ticket,
        tanggal_assign=tanggal_assign,
        tanggal_closed=tanggal_closed,
        nama_aktifitas=nama_aktifitas,
        layanan=layanan,
        status=status,
        pic=pic,
        keterangan=keterangan,
        row_number=row_number,
        item_id=item_id,
    )
    return await _render_tickets_sla_partial(
        request,
        user,
        section="ticket",
        year=active_year,
        status=active_status,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message="Perubahan List Ticket tersimpan ke Google Sheets" if is_edit else "Tiket baru tersimpan ke Google Sheets",
    )


@router.post("/daily-work/tickets-sla/sla", response_class=HTMLResponse)
async def save_sla_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    item_id: str = Form(default=""),
    row_number: int = Form(default=0),
    tanggal: str = Form(default=""),
    nama_aktifitas: str = Form(...),
    status: str = Form(default="In Progress"),
    tanggal_done: str = Form(default=""),
    pic: str = Form(default=""),
    keterangan: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update an SLA BNIDirect row via Code.gs (`saveSla`)."""
    is_edit = int(row_number or 0) >= 2 or bool(item_id.strip())
    await save_sla_entry(
        user,
        tanggal=tanggal,
        nama_aktifitas=nama_aktifitas,
        status=status,
        tanggal_done=tanggal_done,
        pic=pic,
        keterangan=keterangan,
        row_number=row_number,
        item_id=item_id,
    )
    return await _render_tickets_sla_partial(
        request,
        user,
        section="sla",
        year=active_year,
        status=active_status,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message="Perubahan SLA BNIDirect tersimpan ke Google Sheets" if is_edit else "Item SLA WTI baru tersimpan ke Google Sheets",
    )


@router.post("/daily-work/tickets-sla/status", response_class=HTMLResponse)
async def toggle_ticket_sla_status_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    section: str = Form(default="ticket"),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    status: str = Form(...),
    active_year: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Quick-update Ticket or SLA status preserving all other columns."""
    await toggle_ticket_sla_status(
        user,
        section=section,
        status=status,
        row_number=row_number,
        item_id=item_id,
    )
    return await _render_tickets_sla_partial(
        request,
        user,
        section=section,
        year=active_year,
        status=active_status,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message=f"Status diperbarui ke {status}",
    )


@router.post("/daily-work/tickets-sla/delete", response_class=HTMLResponse)
async def delete_ticket_sla_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    section: str = Form(default="ticket"),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a row from List Ticket (`deleteTicket`) or SLA BNIDirect (`deleteSla`)."""
    await delete_ticket_or_sla_entry(
        user,
        section=section,
        row_number=row_number,
        item_id=item_id,
    )
    return await _render_tickets_sla_partial(
        request,
        user,
        section=section,
        year=active_year,
        status=active_status,
        pic=active_pic,
        query=active_q,
        page=active_page,
        toast_message="Baris data berhasil dihapus",
    )


@router.get("/daily-work/tickets-sla/export.xlsx")
async def export_tickets_sla_excel(
    section: str = Query(default="ticket"),
    year: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered List Ticket or SLA BNIDirect rows as Excel (.xlsx)."""
    ts = await get_tickets_sla_page_data(
        section=section,
        year=year,
        status=status,
        pic=pic,
        query=q,
        page=1,
        per_page=5000,
    )
    if ts.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    safe_year = ts["selected_year"].lower().replace(" ", "-")
    if ts["section"] == "sla":
        headers = ["No", "Tanggal", "Nama Aktifitas", "Status", "Tanggal Done", "PIC", "Keterangan"]
        rows: list[list[object]] = [
            [
                idx,
                item["tanggal"],
                item["nama_aktifitas"],
                item["status"],
                item["tanggal_done"] or "-",
                item["pic"],
                item["keterangan"],
            ]
            for idx, item in enumerate(ts["all_items"], start=1)
        ]
        return _build_excel_response(
            headers,
            rows,
            f"dcp-sla-bnidirect-{safe_year}.xlsx",
            sheet_title="SLA BNIDirect",
        )

    headers = [
        "No",
        "No Ticket",
        "Tanggal Assign",
        "Tanggal Closed",
        "Age (Hari)",
        "Nama Aktifitas",
        "Layanan",
        "Status",
        "PIC",
        "Keterangan",
    ]
    rows = [
        [
            idx,
            item["no_ticket"],
            item["tanggal_assign"],
            item["tanggal_closed"] or "-",
            item["age_days"] if item["age_days"] is not None else "-",
            item["nama_aktifitas"],
            item["layanan"],
            item["status"],
            item["pic"],
            item["keterangan"],
        ]
        for idx, item in enumerate(ts["all_items"], start=1)
    ]
    return _build_excel_response(
        headers,
        rows,
        f"dcp-list-ticket-{safe_year}.xlsx",
        sheet_title="List Ticket",
    )


@router.get("/daily-work/{slug}", response_class=HTMLResponse)
async def workspace_daily_work(request: Request, slug: str, user: dict = Depends(require_user)):
    return _render_module_stub(request, user, "daily-work", slug)


async def _render_sr_ifm_partial(
    request: Request,
    user: dict,
    *,
    tab: str = "data",
    stage: str = "non_prod",
    dedup: str = "Semua",
    rubrik: str = "Semua",
    status: str = "Semua",
    aging: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    sr = await get_sr_ifm_page_data(
        tab=tab,
        stage=stage,
        dedup=dedup,
        rubrik=rubrik,
        status=status,
        aging=aging,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_sr_ifm_content.html",
        context={
            "sr": sr,
            "stage_tabs": SR_IFM_STAGE_TABS,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/sr-ifm", response_class=HTMLResponse)
async def partial_sr_ifm(
    request: Request,
    tab: str = Query(default="data"),
    stage: str = Query(default="non_prod"),
    dedup: str = Query(default="Semua"),
    rubrik: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    aging: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing SR IFM Pipeline sub-tabs, filters, table, and cards."""
    return await _render_sr_ifm_partial(
        request,
        user,
        tab=tab,
        stage=stage,
        dedup=dedup,
        rubrik=rubrik,
        status=status,
        aging=aging,
        query=q,
        page=page,
    )


@router.get("/requests-releases/sr-ifm", response_class=HTMLResponse)
async def workspace_sr_ifm(
    request: Request,
    tab: str = Query(default="data"),
    stage: str = Query(default="non_prod"),
    dedup: str = Query(default="Semua"),
    rubrik: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    aging: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Render Bab 7.3.1 Requests & Releases — SR IFM Pipeline (without top KPI section)."""
    sr = await get_sr_ifm_page_data(
        tab=tab,
        stage=stage,
        dedup=dedup,
        rubrik=rubrik,
        status=status,
        aging=aging,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/sr_ifm.html",
        context=_ws_context(
            request,
            user,
            menu="requests",
            extra={
                "sr": sr,
                "sr_tabs": SR_IFM_TABS,
                "stage_tabs": SR_IFM_STAGE_TABS,
                "dedup_filters": SR_IFM_DEDUP_FILTERS,
                "pic_options": _pic_suggestions(user),
            },
        ),
    )


@router.post("/requests-releases/sr-ifm", response_class=HTMLResponse)
async def save_sr_ifm_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    sheet_type: str = Form(default="data"),
    row_number: int = Form(default=0),
    request_id: str = Form(default=""),
    change_id: str = Form(default=""),
    rubrik_divisi: str = Form(default=""),
    divisi: str = Form(default=""),
    department: str = Form(default=""),
    requester: str = Form(default=""),
    layanan: str = Form(default=""),
    detailed_description: str = Form(default=""),
    task_name: str = Form(default=""),
    status: str = Form(default=""),
    c_asignee_l: str = Form(default=""),
    activate_time: str = Form(default=""),
    grouping_aging: str = Form(default=""),
    number_of_task: str = Form(default=""),
    active_tab: str = Form(default="data"),
    active_stage: str = Form(default="non_prod"),
    active_dedup: str = Form(default="Semua"),
    active_rubrik: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_aging: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update an SR IFM row in Data SR IFM or Raw data SR IFM (`saveSrIfm`)."""
    is_edit = int(row_number or 0) >= 2
    try:
        await save_sr_ifm_entry(
            user,
            sheet_type=sheet_type,
            row_number=row_number,
            request_id=request_id,
            change_id=change_id,
            rubrik_divisi=rubrik_divisi,
            divisi=divisi,
            department=department,
            requester=requester,
            layanan=layanan,
            detailed_description=detailed_description,
            task_name=task_name,
            status=status,
            c_asignee_l=c_asignee_l,
            activate_time=activate_time,
            grouping_aging=grouping_aging,
            number_of_task=number_of_task,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_sr_ifm_partial(
        request,
        user,
        tab=active_tab if active_tab in {"data", "raw"} else sheet_type,
        stage=active_stage,
        dedup=active_dedup,
        rubrik=active_rubrik,
        status=active_status,
        aging=active_aging,
        query=active_q,
        page=active_page,
        toast_message="Perubahan SR IFM tersimpan ke Google Sheets" if is_edit else "Data SR IFM tersimpan ke Google Sheets",
    )


@router.post("/requests-releases/sr-ifm/delete", response_class=HTMLResponse)
async def delete_sr_ifm_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    sheet_type: str = Form(default="data"),
    row_number: int = Form(default=0),
    active_tab: str = Form(default="data"),
    active_stage: str = Form(default="non_prod"),
    active_dedup: str = Form(default="Semua"),
    active_rubrik: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_aging: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a row from Data SR IFM or Raw data SR IFM (`deleteSrIfm`)."""
    try:
        await delete_sr_ifm_entry(user, sheet_type=sheet_type, row_number=row_number)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    return await _render_sr_ifm_partial(
        request,
        user,
        tab=active_tab,
        stage=active_stage,
        dedup=active_dedup,
        rubrik=active_rubrik,
        status=active_status,
        aging=active_aging,
        query=active_q,
        page=active_page,
        toast_message="Baris SR IFM berhasil dihapus",
    )


@router.get("/requests-releases/sr-ifm/export.xlsx")
async def export_sr_ifm_excel(
    tab: str = Query(default="data"),
    stage: str = Query(default="non_prod"),
    dedup: str = Query(default="Semua"),
    rubrik: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    aging: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download active SR IFM Pipeline tab as Excel (.xlsx) matching Code.gs columns."""
    sr = await get_sr_ifm_page_data(
        tab=tab,
        stage=stage,
        dedup=dedup,
        rubrik=rubrik,
        status=status,
        aging=aging,
        query=q,
        page=1,
        per_page=5000,
    )
    if sr.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    if sr["tab"] == "count":
        headers = ["No", "PIC", "Closed", "Open", "Total", "% Closed"]
        rows: list[list[object]] = [
            [idx, c["pic"], c["closed"], c["open"], c["total"], f"{c['closed_pct']}%"]
            for idx, c in enumerate(sr["count_rows"], start=1)
        ]
        return _build_excel_response(headers, rows, "dcp-sr-ifm-count-pic.xlsx", sheet_title="Count List SR")

    headers = [
        "No",
        "Dedup Flag",
        "Request ID",
        "Change ID",
        "Rubrik Divisi",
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
    ]
    rows = [
        [
            idx,
            item["dedup_flag"] or "-",
            item["request_id"],
            item["change_id"],
            item["rubrik_divisi"],
            item["divisi"],
            item["department"],
            item["requester"],
            item["layanan"],
            item["detailed_description"] or "-",
            item["task_name"],
            item["status"],
            item["c_asignee_l"],
            item["activate_time"] or "-",
            item["grouping_aging"],
            item["number_of_task"] if item["number_of_task"] != "" else "-",
        ]
        for idx, item in enumerate(sr["all_items"], start=1)
    ]
    safe_tab = sr["tab"] if sr["tab"] != "stages" else f"stage-{sr['stage']}"
    return _build_excel_response(headers, rows, f"dcp-sr-ifm-{safe_tab}.xlsx", sheet_title=sr["tab_label"])


async def _render_referensi_sr_partial(
    request: Request,
    user: dict,
    *,
    jenis: str = "Semua",
    status_dok: str = "Semua",
    status_sr: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    ref_data = await get_referensi_sr_page_data(
        jenis=jenis,
        status_dok=status_dok,
        status_sr=status_sr,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_referensi_sr_content.html",
        context={
            "ref_data": ref_data,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/referensi-sr", response_class=HTMLResponse)
async def partial_referensi_sr(
    request: Request,
    jenis: str = Query(default="Semua"),
    status_dok: str = Query(default="Semua"),
    status_sr: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing Referensi SR MR filters, table, and pagination."""
    return await _render_referensi_sr_partial(
        request,
        user,
        jenis=jenis,
        status_dok=status_dok,
        status_sr=status_sr,
        query=q,
        page=page,
    )


@router.get("/requests-releases/referensi-sr", response_class=HTMLResponse)
async def workspace_referensi_sr(
    request: Request,
    jenis: str = Query(default="Semua"),
    status_dok: str = Query(default="Semua"),
    status_sr: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Workspace Referensi SR MR page (Modul 8 — List referensi SR MR)."""
    ref_data = await get_referensi_sr_page_data(
        jenis=jenis,
        status_dok=status_dok,
        status_sr=status_sr,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/referensi_sr.html",
        context=_ws_context(
            request,
            user,
            menu="requests",
            extra={
                "ref_data": ref_data,
                "page_title": "Referensi SR MR — Workspace DCP Portal",
            },
        ),
    )


@router.post("/requests-releases/referensi-sr", response_class=HTMLResponse)
async def save_referensi_sr_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    tanggal_sr: str = Form(default=""),
    link_dok: str = Form(default=""),
    link_url: str = Form(default=""),
    nama_aktifitas: str = Form(default=""),
    corp: str = Form(default=""),
    jenis_sr: str = Form(default="Deployment"),
    dok_assesment_awal: str = Form(default=""),
    pic: str = Form(default=""),
    status_dok: str = Form(default="In Progress"),
    ket_dok: str = Form(default=""),
    status_sr: str = Form(default="Not Yet"),
    ket_sr: str = Form(default=""),
    active_jenis: str = Form(default="Semua"),
    active_status_dok: str = Form(default="Semua"),
    active_status_sr: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a row in List referensi SR MR (`saveReferensiSr`)."""
    is_edit = int(row_number or 0) >= 2 or bool((item_id or "").strip())
    try:
        await save_referensi_sr_entry(
            user,
            row_number=row_number,
            item_id=item_id,
            tanggal_sr=tanggal_sr,
            link_dok=link_dok,
            link_url=link_url,
            nama_aktifitas=nama_aktifitas,
            corp=corp,
            jenis_sr=jenis_sr,
            dok_assesment_awal=dok_assesment_awal,
            pic=pic,
            status_dok=status_dok,
            ket_dok=ket_dok,
            status_sr=status_sr,
            ket_sr=ket_sr,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_referensi_sr_partial(
        request,
        user,
        jenis=active_jenis,
        status_dok=active_status_dok,
        status_sr=active_status_sr,
        query=active_q,
        page=active_page,
        toast_message="Perubahan Referensi SR MR tersimpan ke Google Sheets"
        if is_edit
        else "Referensi SR MR baru tersimpan ke Google Sheets",
    )


@router.post("/requests-releases/referensi-sr/delete", response_class=HTMLResponse)
async def delete_referensi_sr_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_jenis: str = Form(default="Semua"),
    active_status_dok: str = Form(default="Semua"),
    active_status_sr: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a row from List referensi SR MR (`deleteReferensiSr`)."""
    await delete_referensi_sr_entry(user, row_number=row_number, item_id=item_id)
    return await _render_referensi_sr_partial(
        request,
        user,
        jenis=active_jenis,
        status_dok=active_status_dok,
        status_sr=active_status_sr,
        query=active_q,
        page=active_page,
        toast_message="Baris Referensi SR MR berhasil dihapus",
    )


@router.get("/requests-releases/referensi-sr/export.xlsx")
async def export_referensi_sr_excel(
    jenis: str = Query(default="Semua"),
    status_dok: str = Query(default="Semua"),
    status_sr: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered Referensi SR MR table as Excel (.xlsx) matching Code.gs columns."""
    ref_data = await get_referensi_sr_page_data(
        jenis=jenis,
        status_dok=status_dok,
        status_sr=status_sr,
        query=q,
        page=1,
        per_page=5000,
    )
    if ref_data.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = [
        "No",
        "Tanggal SR",
        "Link Dok",
        "URL Dokumen",
        "Nama Aktifitas",
        "Corp",
        "Jenis SR",
        "Dok Assesment Awal",
        "PIC",
        "Status Dok",
        "Keterangan Dok",
        "Status SR",
        "Keterangan SR",
    ]
    rows: list[list[object]] = [
        [
            idx,
            item["tanggal_sr"] or "-",
            item["link_dok"] or "-",
            item["link_url"] or "-",
            item["nama_aktifitas"] or "-",
            item["corp"] or "-",
            item["jenis_sr"] or "-",
            item["dok_assesment_awal"] or "-",
            item["pic"] or "-",
            item["status_dok"] or "-",
            item["ket_dok"] or "-",
            item["status_sr"] or "-",
            item["ket_sr"] or "-",
        ]
        for idx, item in enumerate(ref_data["all_items"], start=1)
    ]
    return _build_excel_response(headers, rows, "dcp-referensi-sr-mr.xlsx", sheet_title="Referensi SR MR")


async def _render_ba_deployment_partial(
    request: Request,
    user: dict,
    *,
    year: str = "Semua",
    sistem: str = "Semua",
    pic: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    ba = await get_ba_deployment_page_data(
        year=year,
        sistem=sistem,
        pic=pic,
        status=status,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_ba_deployment_content.html",
        context={
            "ba": ba,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/ba-deployment", response_class=HTMLResponse)
async def partial_ba_deployment(
    request: Request,
    year: str = Query(default="Semua"),
    sistem: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing BA Deployment filters, table, and mobile cards."""
    return await _render_ba_deployment_partial(
        request,
        user,
        year=year,
        sistem=sistem,
        pic=pic,
        status=status,
        query=q,
        page=page,
    )


@router.get("/requests-releases/ba-deployment", response_class=HTMLResponse)
async def workspace_ba_deployment(
    request: Request,
    year: str = Query(default="Semua"),
    sistem: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Workspace Berita Acara (BA) Deployment page (Modul 8 — BA Deployment)."""
    ba = await get_ba_deployment_page_data(
        year=year,
        sistem=sistem,
        pic=pic,
        status=status,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/ba_deployment.html",
        context=_ws_context(
            request,
            user,
            menu="requests",
            extra={
                "ba": ba,
                "page_title": "BA Deployment — Workspace DCP Portal",
            },
        ),
    )


@router.post("/requests-releases/ba-deployment", response_class=HTMLResponse)
async def save_ba_deployment_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    prod_date: str = Form(default=""),
    sistem: str = Form(default=""),
    cr_ir_mr_no: str = Form(default=""),
    description: str = Form(default=""),
    pic: str = Form(default=""),
    status: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_sistem: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a row in BA Deployment (`saveBaDeployment`)."""
    is_edit = int(row_number or 0) >= 2 or bool((item_id or "").strip())
    try:
        await save_ba_deployment_entry(
            user,
            row_number=row_number,
            item_id=item_id,
            prod_date=prod_date,
            sistem=sistem,
            cr_ir_mr_no=cr_ir_mr_no,
            description=description,
            pic=pic,
            status=status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_ba_deployment_partial(
        request,
        user,
        year=active_year,
        sistem=active_sistem,
        pic=active_pic,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message="Perubahan BA Deployment tersimpan ke Google Sheets"
        if is_edit
        else "BA Deployment baru tersimpan ke Google Sheets",
    )


@router.post("/requests-releases/ba-deployment/delete", response_class=HTMLResponse)
async def delete_ba_deployment_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_sistem: str = Form(default="Semua"),
    active_pic: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a row from BA Deployment (`deleteBaDeployment`)."""
    await delete_ba_deployment_entry(user, row_number=row_number, item_id=item_id)
    return await _render_ba_deployment_partial(
        request,
        user,
        year=active_year,
        sistem=active_sistem,
        pic=active_pic,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message="Baris BA Deployment berhasil dihapus",
    )


@router.get("/requests-releases/ba-deployment/export.xlsx")
async def export_ba_deployment_excel(
    year: str = Query(default="Semua"),
    sistem: str = Query(default="Semua"),
    pic: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered BA Deployment table as Excel (.xlsx) matching Code.gs columns."""
    ba = await get_ba_deployment_page_data(
        year=year,
        sistem=sistem,
        pic=pic,
        status=status,
        query=q,
        page=1,
        per_page=5000,
    )
    if ba.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = [
        "No",
        "Prod Date",
        "Sistem",
        "CR/IR/MR No.",
        "Description",
        "PIC",
        "Status",
    ]
    rows: list[list[object]] = [
        [
            idx,
            item["prod_date"] or "-",
            item["sistem"] or "-",
            item["cr_ir_mr_no"] or "-",
            item["description"] or "-",
            item["pic"] or "-",
            item["status"] or "-",
        ]
        for idx, item in enumerate(ba["all_items"], start=1)
    ]
    return _build_excel_response(headers, rows, "dcp-ba-deployment.xlsx", sheet_title="BA Deployment")


@router.get("/requests-releases/{slug}", response_class=HTMLResponse)
async def workspace_requests_releases(request: Request, slug: str, user: dict = Depends(require_user)):
    return _render_module_stub(request, user, "requests-releases", slug)


async def _render_uptime_partial(
    request: Request,
    user: dict,
    *,
    tab: str = "",
    app_filter: str = "Semua",
    existing_filter: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    up = await get_maximize_uptime_page_data(
        tab=tab,
        app_filter=app_filter,
        existing_filter=existing_filter,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_uptime_content.html",
        context={
            "up": up,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/uptime", response_class=HTMLResponse)
async def partial_maximize_uptime(
    request: Request,
    tab: str = Query(default=""),
    app: str = Query(default="Semua"),
    existing: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing Maximize Uptime Category/Sub-Kategori accordions or Catatan Uptime tab."""
    return await _render_uptime_partial(
        request,
        user,
        tab=tab,
        app_filter=app,
        existing_filter=existing,
        query=q,
        page=page,
    )


@router.get("/system-health/uptime", response_class=HTMLResponse)
async def workspace_maximize_uptime(
    request: Request,
    tab: str = Query(default=""),
    app: str = Query(default="Semua"),
    existing: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Workspace Maximize Uptime V2 (sheet 'Uptime_terstruktur' & sheet 'catatan uptime')."""
    up = await get_maximize_uptime_page_data(
        tab=tab,
        app_filter=app,
        existing_filter=existing,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/uptime.html",
        context=_ws_context(
            request,
            user,
            menu="health",
            extra={
                "up": up,
                "page_title": "Maximize Uptime — Workspace DCP Portal",
            },
        ),
    )


@router.post("/system-health/uptime", response_class=HTMLResponse)
async def save_maximize_uptime_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    tanggal: str = Form(default=""),
    kategori: str = Form(default=""),
    sub_kategori: str = Form(default=""),
    no: str = Form(default=""),
    aplikasi: str = Form(default=""),
    nama_aktifitas: str = Form(default=""),
    pic: str = Form(default=""),
    target: str = Form(default=""),
    plan: str = Form(default=""),
    existing: str = Form(default=""),
    keterangan: str = Form(default=""),
    w2_maret: str = Form(default=""),
    w3_maret: str = Form(default=""),
    w4_maret: str = Form(default=""),
    progress_7_april: str = Form(default=""),
    active_tab: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_existing: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a row in 'Uptime Terstruktur'."""
    is_edit = int(row_number or 0) >= 2 or bool((item_id or "").strip())
    try:
        saved = await save_uptime_entry(
            user,
            row_number=row_number,
            item_id=item_id,
            tanggal=tanggal,
            kategori=kategori,
            sub_kategori=sub_kategori,
            no=no,
            aplikasi=aplikasi,
            nama_aktifitas=nama_aktifitas,
            pic=pic,
            target=target,
            plan=plan,
            existing=existing,
            keterangan=keterangan,
            w2_maret=w2_maret,
            w3_maret=w3_maret,
            w4_maret=w4_maret,
            progress_7_april=progress_7_april,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_uptime_partial(
        request,
        user,
        tab=saved["kategori"] if saved.get("kategori") else active_tab,
        app_filter=active_app,
        existing_filter=active_existing,
        query=active_q,
        page=active_page,
        toast_message="Perubahan item Uptime tersimpan ke Google Sheets"
        if is_edit
        else "Item Uptime baru ditambahkan ke Google Sheets",
    )


@router.post("/system-health/uptime/delete", response_class=HTMLResponse)
async def delete_maximize_uptime_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_tab: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_existing: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a row from 'Uptime Terstruktur'."""
    await delete_uptime_entry(user, row_number=row_number, item_id=item_id)
    return await _render_uptime_partial(
        request,
        user,
        tab=active_tab,
        app_filter=active_app,
        existing_filter=active_existing,
        query=active_q,
        page=active_page,
        toast_message="Item Uptime berhasil dihapus",
    )


@router.post("/system-health/uptime/subcategory", response_class=HTMLResponse)
async def save_uptime_subcategory_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    mode: str = Form(default="create"),
    kategori: str = Form(default=""),
    sub_kategori: str = Form(default=""),
    old_sub_kategori: str = Form(default=""),
    aplikasi: str = Form(default=""),
    nama_aktifitas: str = Form(default=""),
    pic: str = Form(default=""),
    target: str = Form(default=""),
    plan: str = Form(default=""),
    existing: str = Form(default=""),
    keterangan: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_existing: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or rename a Sub Kategori within a Kategori."""
    try:
        res = await save_uptime_subcategory_entry(
            user,
            mode=mode,
            kategori=kategori,
            sub_kategori=sub_kategori,
            old_sub_kategori=old_sub_kategori,
            aplikasi=aplikasi,
            nama_aktifitas=nama_aktifitas,
            pic=pic,
            target=target,
            plan=plan,
            existing=existing,
            keterangan=keterangan,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    msg = (
        f"Sub Kategori diubah menjadi {res['sub_kategori']}"
        if mode.strip().lower() == "rename"
        else f"Sub Kategori '{res['sub_kategori']}' ditambahkan"
    )
    return await _render_uptime_partial(
        request,
        user,
        tab=res["kategori"],
        app_filter=active_app,
        existing_filter=active_existing,
        query=active_q,
        page=active_page,
        toast_message=msg,
    )


@router.post("/system-health/uptime/subcategory/delete", response_class=HTMLResponse)
async def delete_uptime_subcategory_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    kategori: str = Form(default=""),
    sub_kategori: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_existing: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a Sub Kategori and its rows inside a Kategori."""
    try:
        await delete_uptime_subcategory_entry(user, kategori=kategori, sub_kategori=sub_kategori)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_uptime_partial(
        request,
        user,
        tab=kategori,
        app_filter=active_app,
        existing_filter=active_existing,
        query=active_q,
        page=active_page,
        toast_message=f"Sub Kategori '{sub_kategori}' dihapus",
    )


@router.post("/system-health/uptime/catatan", response_class=HTMLResponse)
async def save_catatan_uptime_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    tanggal: str = Form(default=""),
    nama_catatan: str = Form(default=""),
    link: str = Form(default=""),
    link_url: str = Form(default=""),
    isi_catatan: str = Form(default=""),
    active_tab: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_existing: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a row in 'catatan uptime'."""
    is_edit = int(row_number or 0) >= 2 or bool((item_id or "").strip())
    try:
        await save_catatan_uptime_entry(
            user,
            row_number=row_number,
            item_id=item_id,
            tanggal=tanggal,
            nama_catatan=nama_catatan,
            link=link,
            link_url=link_url,
            isi_catatan=isi_catatan,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_uptime_partial(
        request,
        user,
        tab=active_tab or UPTIME_CATATAN_TAB_KEY,
        app_filter=active_app,
        existing_filter=active_existing,
        query=active_q,
        page=active_page,
        toast_message="Perubahan Catatan Uptime tersimpan"
        if is_edit
        else "Catatan Uptime baru tersimpan",
    )


@router.post("/system-health/uptime/catatan/delete", response_class=HTMLResponse)
async def delete_catatan_uptime_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_tab: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_existing: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a row from 'catatan uptime'."""
    await delete_catatan_uptime_entry(user, row_number=row_number, item_id=item_id)
    return await _render_uptime_partial(
        request,
        user,
        tab=active_tab or UPTIME_CATATAN_TAB_KEY,
        app_filter=active_app,
        existing_filter=active_existing,
        query=active_q,
        page=active_page,
        toast_message="Catatan Uptime berhasil dihapus",
    )


@router.get("/system-health/uptime/export.xlsx")
async def export_maximize_uptime_excel(
    tab: str = Query(default=""),
    app: str = Query(default="Semua"),
    existing: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download active Maximize Uptime tab ('Uptime Terstruktur' or 'catatan uptime') as Excel (.xlsx)."""
    up = await get_maximize_uptime_page_data(
        tab=tab,
        app_filter=app,
        existing_filter=existing,
        query=q,
        page=1,
        per_page=5000,
    )
    if up.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    if up["is_catatan_tab"]:
        headers = ["No", "Tanggal", "Nama Catatan", "Link", "URL Link", "Isi Catatan"]
        rows: list[list[object]] = [
            [
                idx,
                n["tanggal"] or "-",
                n["nama_catatan"] or "-",
                n["link"] or "-",
                n["link_url"] or "-",
                n["isi_catatan"] or "-",
            ]
            for idx, n in enumerate(up["all_notes"], start=1)
        ]
        return _build_excel_response(headers, rows, "dcp-catatan-uptime.xlsx", sheet_title="catatan uptime")

    headers = [
        "No",
        "Tanggal",
        "Kategori",
        "Sub Kategori",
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
    ]
    rows = [
        [
            item["no"] or idx,
            item["tanggal"] or "-",
            item["kategori"] or "-",
            item["sub_kategori"] or "-",
            item["aplikasi"] or "-",
            item["nama_aktifitas"] or "-",
            item["pic"] or "-",
            item["target"] or "-",
            item["plan"] or "-",
            item["existing"] or "-",
            item["keterangan"] or "-",
            item["w2_maret"] or "-",
            item["w3_maret"] or "-",
            item["w4_maret"] or "-",
            item["progress_7_april"] or "-",
        ]
        for idx, item in enumerate(up["cat_items"], start=1)
    ]
    return _build_excel_response(headers, rows, "dcp-maximize-uptime.xlsx", sheet_title="Uptime Terstruktur")


# ---------------------------------------------------------------------------
# System Health -> Capacity Planning (/workspace/system-health/capacity)
# ---------------------------------------------------------------------------

async def _render_capacity_partial(
    request: Request,
    user: dict,
    *,
    app_name: str = "",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    cap = await get_capacity_planning_page_data(app=app_name, query=query, page=page)
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_capacity_content.html",
        context={
            "cap": cap,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/capacity", response_class=HTMLResponse)
async def partial_capacity_planning(
    request: Request,
    app: str = Query(default=""),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing Capacity Planning 3 snapshot cards & grouped log table."""
    return await _render_capacity_partial(request, user, app_name=app, query=q, page=page)


@router.get("/system-health/capacity", response_class=HTMLResponse)
async def workspace_capacity_planning(
    request: Request,
    app: str = Query(default=""),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Workspace Capacity Planning (sheet 'Capacity Planning')."""
    cap = await get_capacity_planning_page_data(app=app, query=q, page=page)
    return templates.TemplateResponse(
        request=request,
        name="workspace/capacity.html",
        context=_ws_context(
            request,
            user,
            menu="health",
            extra={
                "cap": cap,
                "page_title": "Capacity Planning — Workspace DCP Portal",
            },
        ),
    )


@router.post("/system-health/capacity", response_class=HTMLResponse)
async def save_capacity_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    block_end_row: int = Form(default=0),
    item_id: str = Form(default=""),
    tanggal: str = Form(default=""),
    aplikasi: str = Form(default=""),
    no: str = Form(default=""),
    user_id: str = Form(default=""),
    item: str = Form(default=""),
    volume: str = Form(default=""),
    servers_json: str = Form(default=""),
    ip_address: str = Form(default=""),
    storage_size: str = Form(default=""),
    storage_usage: str = Form(default=""),
    cpu_size: str = Form(default=""),
    cpu_usage: str = Form(default=""),
    memory_size: str = Form(default=""),
    memory_usage: str = Form(default=""),
    active_app: str = Form(default=""),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a merged Capacity Planning block (1+ server rows) in 'Capacity Planning'."""
    is_edit = int(row_number or 0) >= 2 or bool((item_id or "").strip())
    parsed_servers = None
    if (servers_json or "").strip():
        try:
            loaded = json.loads(servers_json)
            if isinstance(loaded, list):
                parsed_servers = loaded
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Format data server tidak valid.") from exc

    try:
        saved = await save_capacity_entry(
            user,
            row_number=row_number,
            block_end_row=block_end_row,
            item_id=item_id,
            tanggal=tanggal,
            aplikasi=aplikasi,
            no=no,
            user_id=user_id,
            item=item,
            volume=volume,
            servers=parsed_servers,
            ip_address=ip_address,
            storage_size=storage_size,
            storage_usage=storage_usage,
            cpu_size=cpu_size,
            cpu_usage=cpu_usage,
            memory_size=memory_size,
            memory_usage=memory_usage,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_capacity_partial(
        request,
        user,
        app_name=saved["aplikasi"] if saved.get("aplikasi") else active_app,
        query=active_q,
        page=1 if not is_edit else active_page,
        toast_message="Perubahan Capacity Planning tersimpan ke Google Sheets"
        if is_edit
        else "Log Capacity Planning baru ditambahkan ke Google Sheets",
    )


@router.post("/system-health/capacity/delete", response_class=HTMLResponse)
async def delete_capacity_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    block_end_row: int = Form(default=0),
    item_id: str = Form(default=""),
    active_app: str = Form(default=""),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a Capacity Planning merged block from 'Capacity Planning'."""
    await delete_capacity_entry(user, row_number=row_number, block_end_row=block_end_row, item_id=item_id)
    return await _render_capacity_partial(
        request,
        user,
        app_name=active_app,
        query=active_q,
        page=active_page,
        toast_message="Log Capacity Planning berhasil dihapus",
    )


@router.get("/system-health/capacity/export.xlsx")
async def export_capacity_excel(
    app: str = Query(default=""),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download active Capacity Planning tab blocks (flattened per server row) as Excel (.xlsx)."""
    cap = await get_capacity_planning_page_data(app=app, query=q, page=1, per_page=5000)
    if cap.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = [
        "No",
        "Tanggal",
        "Aplikasi",
        "User ID",
        "Item (Frek Transaksi)",
        "Volume (Total Nominal)",
        "IP Address",
        "Storage Size",
        "Storage Usage",
        "CPU Size",
        "CPU Usage",
        "Memory Size",
        "Memory Usage",
    ]
    rows: list[list[object]] = []
    for idx, row in enumerate(cap["all_filtered_rows"], start=1):
        for sv in (row.get("servers") or [row]):
            rows.append(
                [
                    idx,
                    row["tanggal_display"] or row["tanggal"] or "-",
                    row["aplikasi"] or "-",
                    row["user_id"] or "-",
                    row["item"] or "-",
                    row["volume"] or "-",
                    sv["ip_address"] or "-",
                    sv["storage_size"] or "-",
                    sv["storage_usage"] or "-",
                    sv["cpu_size"] or "-",
                    sv["cpu_usage"] or "-",
                    sv["memory_size"] or "-",
                    sv["memory_usage"] or "-",
                ]
            )
    return _build_excel_response(headers, rows, "dcp-capacity-planning.xlsx", sheet_title="Capacity Planning")


@router.get("/system-health/{slug}", response_class=HTMLResponse)
async def workspace_system_health(request: Request, slug: str, user: dict = Depends(require_user)):
    return _render_module_stub(request, user, "system-health", slug)


# ---------------------------------------------------------------------------
# Directory & Notes -> Handover OTI V2 (/workspace/directory-notes/handover)
# ---------------------------------------------------------------------------

async def _render_handover_partial(
    request: Request,
    user: dict,
    *,
    app_filter: str = "Semua",
    jalur_filter: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    ho = await get_handover_oti_page_data(
        app=app_filter,
        jalur=jalur_filter,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_handover_content.html",
        context={
            "ho": ho,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/handover", response_class=HTMLResponse)
async def partial_handover_oti(
    request: Request,
    app: str = Query(default="Semua"),
    jalur: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing Handover OTI V2 card grid & options."""
    return await _render_handover_partial(
        request,
        user,
        app_filter=app,
        jalur_filter=jalur,
        query=q,
        page=page,
    )


@router.get("/directory-notes/handover", response_class=HTMLResponse)
async def workspace_handover_oti(
    request: Request,
    app: str = Query(default="Semua"),
    jalur: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Workspace Handover OTI V2 (sheet 'Handover Terstruktur')."""
    ho = await get_handover_oti_page_data(
        app=app,
        jalur=jalur,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/handover.html",
        context=_ws_context(
            request,
            user,
            menu="directory",
            extra={
                "ho": ho,
                "page_title": "Handover OTI — Workspace DCP Portal",
            },
        ),
    )


@router.post("/directory-notes/handover", response_class=HTMLResponse)
async def save_handover_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    aplikasi: str = Form(default=""),
    dokumen_handover: str = Form(default=""),
    nama_dokumen: str = Form(default=""),
    uic: str = Form(default=""),
    isp_ppo: str = Form(default=""),
    tgl_diserahkan: str = Form(default=""),
    app_svm: str = Form(default=""),
    tgl_diterima: str = Form(default=""),
    keterangan: str = Form(default=""),
    w4_maret: str = Form(default=""),
    progress_7_april: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_jalur: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update a document item in 'Handover OTI'."""
    is_edit = int(row_number or 0) >= 2 or bool((item_id or "").strip())
    try:
        await save_handover_entry(
            user,
            row_number=row_number,
            item_id=item_id,
            aplikasi=aplikasi,
            dokumen_handover=dokumen_handover,
            nama_dokumen=nama_dokumen,
            uic=uic,
            isp_ppo=isp_ppo,
            tgl_diserahkan=tgl_diserahkan,
            app_svm=app_svm,
            tgl_diterima=tgl_diterima,
            keterangan=keterangan,
            w4_maret=w4_maret,
            progress_7_april=progress_7_april,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_handover_partial(
        request,
        user,
        app_filter=active_app,
        jalur_filter=active_jalur,
        query=active_q,
        page=1 if not is_edit else active_page,
        toast_message="Perubahan Handover OTI tersimpan ke Google Sheets"
        if is_edit
        else "Dokumen Handover OTI baru ditambahkan ke Google Sheets",
    )


@router.post("/directory-notes/handover/toggle", response_class=HTMLResponse)
async def toggle_handover_status_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    field: str = Form(default=""),
    value: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_jalur: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Inline toggle ISP-PPO or APP/SVM status on a Handover OTI card."""
    try:
        res = await toggle_handover_status_entry(
            user,
            row_number=row_number,
            item_id=item_id,
            field=field,
            value=value,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    label_field = "ISP-PPO" if res["field"] == "isp_ppo" else "APP/SVM"
    return await _render_handover_partial(
        request,
        user,
        app_filter=active_app,
        jalur_filter=active_jalur,
        query=active_q,
        page=active_page,
        toast_message=f"Status {label_field} diubah menjadi {res['value'] or '-'}",
    )


@router.post("/directory-notes/handover/delete", response_class=HTMLResponse)
async def delete_handover_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_app: str = Form(default="Semua"),
    active_jalur: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a row from 'Handover OTI' safely preserving Aplikasi vertical merges."""
    await delete_handover_entry(user, row_number=row_number, item_id=item_id)
    return await _render_handover_partial(
        request,
        user,
        app_filter=active_app,
        jalur_filter=active_jalur,
        query=active_q,
        page=active_page,
        toast_message="Dokumen Handover OTI berhasil dihapus",
    )


@router.get("/directory-notes/handover/export.xlsx")
async def export_handover_excel(
    app: str = Query(default="Semua"),
    jalur: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered Handover OTI rows as Excel (.xlsx) aligned with sheet columns."""
    ho = await get_handover_oti_page_data(app=app, jalur=jalur, query=q, page=1, per_page=5000)
    if ho.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = [
        "No",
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
    ]
    rows: list[list[object]] = [
        [
            idx,
            row["aplikasi"] or "-",
            row["dokumen_handover"] or "-",
            row["nama_dokumen"] or "-",
            row["uic"] or "-",
            row["isp_ppo"] or "-",
            row["tgl_diserahkan_display"] if row["tgl_diserahkan"] else "-",
            row["app_svm"] or "-",
            row["tgl_diterima_display"] if row["tgl_diterima"] else "-",
            row["keterangan"] or "-",
            row["w4_maret"] or "-",
            row["progress_7_april"] or "-",
        ]
        for idx, row in enumerate(ho["all_filtered_rows"], start=1)
    ]
    return _build_excel_response(headers, rows, "dcp-handover-oti.xlsx", sheet_title="Handover Terstruktur")

# ---------------------------------------------------------------------------
# Directory & Notes -> OFI Log (/workspace/directory-notes/ofi)
# ---------------------------------------------------------------------------

async def _render_ofi_partial(
    request: Request,
    user: dict,
    *,
    year: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    ofi = await get_ofi_log_page_data(
        year=year,
        status=status,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_ofi_content.html",
        context={
            "ofi": ofi,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/ofi", response_class=HTMLResponse)
async def partial_ofi_log(
    request: Request,
    year: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """HTMX partial refreshing OFI Log table & mobile cards."""
    return await _render_ofi_partial(request, user, year=year, status=status, query=q, page=page)


@router.get("/directory-notes/ofi", response_class=HTMLResponse)
async def workspace_ofi_log(
    request: Request,
    year: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_user),
):
    """Workspace OFI Log (sheet 'OFI')."""
    ofi = await get_ofi_log_page_data(year=year, status=status, query=q, page=page)
    return templates.TemplateResponse(
        request=request,
        name="workspace/ofi.html",
        context=_ws_context(
            request,
            user,
            menu="directory",
            extra={
                "ofi": ofi,
                "page_title": "OFI Log — Workspace DCP Portal",
            },
        ),
    )


@router.post("/directory-notes/ofi", response_class=HTMLResponse)
async def save_ofi_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    tanggal: str = Form(default=""),
    opportunity_for_improvement: str = Form(default=""),
    gap: str = Form(default=""),
    improvement: str = Form(default=""),
    tujuan: str = Form(default=""),
    pic: str = Form(default=""),
    status: str = Form(default="Open"),
    keterangan: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Create or update an OFI row in 'OFI'."""
    is_edit = int(row_number or 0) >= 2 or bool((item_id or "").strip())
    try:
        await save_ofi_entry(
            user,
            row_number=row_number,
            item_id=item_id,
            tanggal=tanggal,
            opportunity_for_improvement=opportunity_for_improvement,
            gap=gap,
            improvement=improvement,
            tujuan=tujuan,
            pic=pic,
            status=status,
            keterangan=keterangan,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_ofi_partial(
        request,
        user,
        year=active_year,
        status=active_status,
        query=active_q,
        page=1 if not is_edit else active_page,
        toast_message="Perubahan OFI tersimpan ke Google Sheets"
        if is_edit
        else "Catatan OFI baru ditambahkan ke Google Sheets",
    )


@router.post("/directory-notes/ofi/status", response_class=HTMLResponse)
async def toggle_ofi_status_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    status: str = Form(default="Open"),
    active_year: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Inline status change from OFI table/card Status pill."""
    res = await toggle_ofi_status_entry(
        user,
        row_number=row_number,
        item_id=item_id,
        status=status,
    )
    return await _render_ofi_partial(
        request,
        user,
        year=active_year,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message=f"Status OFI diperbarui ke {res['status']}",
    )


@router.post("/directory-notes/ofi/delete", response_class=HTMLResponse)
async def delete_ofi_route(
    request: Request,
    user: dict = Depends(require_roles("Admin", "PIC")),
    row_number: int = Form(default=0),
    item_id: str = Form(default=""),
    active_year: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete an OFI row from 'OFI'."""
    await delete_ofi_entry(user, row_number=row_number, item_id=item_id)
    return await _render_ofi_partial(
        request,
        user,
        year=active_year,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message="Catatan OFI berhasil dihapus",
    )   


@router.get("/directory-notes/ofi/export.xlsx")
async def export_ofi_excel(
    year: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_user),
):
    """Download filtered OFI Log rows as Excel (.xlsx) aligned with 9 sheet columns."""
    ofi = await get_ofi_log_page_data(year=year, status=status, query=q, page=1, per_page=5000)
    if ofi.get("data_unavailable"):
        raise HTTPException(503, "Data Google Sheets belum tersedia untuk diekspor.")
    headers = [
        "No",
        "Tanggal (mm-dd-yyyy)",
        "Opportunity For Improvement",
        "Gap",
        "Improvement",
        "Tujuan",
        "PIC",
        "Status",
        "Keterangan",
    ]
    rows: list[list[object]] = [
        [
            idx,
            row["tanggal_display"] if row["tanggal"] else "-",
            row["opportunity_for_improvement"] or "-",
            row["gap"] or "-",
            row["improvement"] or "-",
            row["tujuan"] or "-",
            row["pic"] or "-",
            row["status"] or "-",
            row["keterangan"] or "-",
        ]
        for idx, row in enumerate(ofi["all_filtered_rows"], start=1)
    ]
    return _build_excel_response(headers, rows, "dcp-ofi-log.xlsx", sheet_title="OFI Log")


@router.get("/directory-notes/{slug}", response_class=HTMLResponse)
async def workspace_directory_notes(request: Request, slug: str, user: dict = Depends(require_user)):
    return _render_module_stub(request, user, "directory-notes", slug)

# ---------------------------------------------------------------------------
# Settings (Admin Only) -> User Management (/workspace/settings/users)
# ---------------------------------------------------------------------------

async def _render_users_partial(
    request: Request,
    user: dict,
    *,
    role: str = "Semua",
    status: str = "Semua",
    query: str = "",
    page: int = 1,
    toast_message: str | None = None,
):
    um = await get_users_page_data(
        user,
        role=role,
        status=status,
        query=query,
        page=page,
    )
    resp = templates.TemplateResponse(
        request=request,
        name="partials/workspace_users_content.html",
        context={
            "um": um,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )
    if toast_message:
        resp.headers["HX-Trigger"] = json.dumps({"workspace-toast": {"message": toast_message}})
    return resp


@router.get("/partials/users", response_class=HTMLResponse)
async def partial_users(
    request: Request,
    role: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_roles("Admin")),
):
    """HTMX partial refreshing User Management table & mobile cards (Admin only)."""
    return await _render_users_partial(request, user, role=role, status=status, query=q, page=page)


@router.get("/settings/users", response_class=HTMLResponse)
async def workspace_users(
    request: Request,
    role: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_roles("Admin")),
):
    """Workspace User Management page (SQLite, Admin only)."""
    um = await get_users_page_data(user, role=role, status=status, query=q, page=page)
    return templates.TemplateResponse(
        request=request,
        name="workspace/users.html",
        context=_ws_context(
            request,
            user,
            menu="settings",
            extra={
                "um": um,
                "page_title": "User Management — Workspace DCP Portal",
            },
        ),
    )


@router.post("/settings/users/create", response_class=HTMLResponse)
async def create_user_route(
    request: Request,
    user: dict = Depends(require_roles("Admin")),
    username: str = Form(default=""),
    password: str = Form(default=""),
    nama_lengkap: str = Form(default=""),
    role: str = Form(default="Viewer"),
    status: str = Form(default="Active"),
    active_role: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
):
    """Create a new SQLite account."""
    try:
        created = await create_user_entry(
            user,
            username=username,
            password=password,
            nama_lengkap=nama_lengkap,
            role=role,
            status=status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_users_partial(
        request,
        user,
        role=active_role,
        status=active_status,
        query=active_q,
        page=1,
        toast_message=f"Akun {created['username']} ({created['role']}) berhasil ditambahkan",
    )


@router.post("/settings/users/update", response_class=HTMLResponse)
async def update_user_route(
    request: Request,
    user: dict = Depends(require_roles("Admin")),
    user_id: str = Form(default=""),
    nama_lengkap: str = Form(default=""),
    role: str = Form(default=""),
    status: str = Form(default=""),
    password: str = Form(default=""),
    active_role: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Update a SQLite account or reset its password."""
    try:
        await update_user_entry(
            user,
            user_id=user_id,
            nama_lengkap=nama_lengkap,
            role=role,
            status=status,
            password=password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    msg = "Password & data akun berhasil diperbarui" if password else "Perubahan akun berhasil disimpan"
    return await _render_users_partial(
        request,
        user,
        role=active_role,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message=msg,
    )


@router.post("/settings/users/delete", response_class=HTMLResponse)
async def delete_user_route(
    request: Request,
    user: dict = Depends(require_roles("Admin")),
    user_id: str = Form(default=""),
    active_role: str = Form(default="Semua"),
    active_status: str = Form(default="Semua"),
    active_q: str = Form(default=""),
    active_page: int = Form(default=1),
):
    """Delete a SQLite account (Admin only, cannot delete self)."""
    try:
        await delete_user_entry(user, user_id=user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await _render_users_partial(
        request,
        user,
        role=active_role,
        status=active_status,
        query=active_q,
        page=active_page,
        toast_message=f"Akun {user_id} berhasil dihapus",
    )


@router.get("/settings/users/export.xlsx")
async def export_users_excel(
    role: str = Query(default="Semua"),
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_roles("Admin")),
):
    """Download filtered SQLite accounts as Excel (.xlsx) without password hashes."""
    um = await get_users_page_data(user, role=role, status=status, query=q, page=1, per_page=5000)
    headers = ["No", "User ID", "Username", "Nama Lengkap", "Role", "Status", "Last Login"]
    rows: list[list[object]] = [
        [
            idx,
            row["user_id"],
            row["username"],
            row["nama_lengkap"],
            row["role"],
            row["status"],
            row["last_login"],
        ]
        for idx, row in enumerate(um["all_filtered_rows"], start=1)
    ]
    return _build_excel_response(headers, rows, "dcp-user-management.xlsx", sheet_title="_Users")


# ---------------------------------------------------------------------------
# Settings (Admin Only) -> Audit Log (/workspace/settings/audit-log)
# ---------------------------------------------------------------------------

async def _render_audit_log_partial(
    request: Request,
    user: dict,
    *,
    action: str = "Semua",
    target_sheet: str = "Semua",
    query: str = "",
    page: int = 1,
):
    al = await get_audit_log_page_data(
        user,
        action=action,
        target_sheet=target_sheet,
        query=query,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="partials/workspace_audit_log_content.html",
        context={
            "al": al,
            "current_user": user,
            "can_edit": can_edit_workspace(user),
            "is_admin": is_admin(user),
        },
    )


@router.get("/partials/audit-log", response_class=HTMLResponse)
async def partial_audit_log(
    request: Request,
    action: str = Query(default="Semua"),
    target_sheet: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_roles("Admin")),
):
    """HTMX partial endpoint for filtered & paginated _AuditLog entries (Admin only)."""
    return await _render_audit_log_partial(
        request,
        user,
        action=action,
        target_sheet=target_sheet,
        query=q,
        page=page,
    )


@router.get("/settings/audit-log", response_class=HTMLResponse)
async def workspace_audit_log(
    request: Request,
    action: str = Query(default="Semua"),
    target_sheet: str = Query(default="Semua"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    user: dict = Depends(require_roles("Admin")),
):
    """Render the Admin-only read-only SQLite Audit Log page."""
    al = await get_audit_log_page_data(
        user,
        action=action,
        target_sheet=target_sheet,
        query=q,
        page=page,
    )
    return templates.TemplateResponse(
        request=request,
        name="workspace/audit_log.html",
        context=_ws_context(request, user, menu="settings", extra={"al": al}),
    )


@router.get("/settings/audit-log/export.xlsx")
async def export_audit_log_excel(
    action: str = Query(default="Semua"),
    target_sheet: str = Query(default="Semua"),
    q: str = Query(default=""),
    user: dict = Depends(require_roles("Admin")),
):
    """Download filtered _AuditLog entries as Excel (.xlsx)."""
    al = await get_audit_log_page_data(
        user,
        action=action,
        target_sheet=target_sheet,
        query=q,
        page=1,
        per_page=5000,
    )
    headers = ["No", "Log ID", "Timestamp", "Username", "Action", "Target Sheet", "Record ID", "Summary Change"]
    rows: list[list[object]] = [
        [
            idx,
            row["log_id"],
            row["timestamp"],
            row["username"],
            row["action"],
            row["target_sheet"],
            row["record_id"],
            row["summary_change"],
        ]
        for idx, row in enumerate(al["all_filtered_rows"], start=1)
    ]
    return _build_excel_response(headers, rows, "dcp-audit-log.xlsx", sheet_title="_AuditLog")


@router.get("/settings/{slug}", response_class=HTMLResponse)
async def workspace_settings(request: Request, slug: str, user: dict = Depends(require_roles("Admin"))):
    return _render_module_stub(request, user, "settings", slug)
