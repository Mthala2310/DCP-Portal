"""Public Portal routes (Layer 1 Beranda & Layer 2 Sub-Pages + HTMX partials)."""

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from core.config import BASE_DIR
from core.security import get_current_user
from services.gas_client import (
    KABAR_CATEGORIES,
    MAINTENANCE_FILTER_OPTIONS,
    PIC_DIRECTORY_CATEGORIES,
    filter_kabar_articles,
    filter_maintenance_schedules,
    filter_pic_applications,
    get_app_detail_context,
    get_kabar_article_context,
    get_public_portal,
    get_status_layanan_context,
    search_portal_items,
)

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """Render Layer 1 Beranda Portal (7 editorial sections, no login required)."""
    portal = await get_public_portal()
    return templates.TemplateResponse(
        request=request,
        name="public/index.html",
        context={
            "portal": portal,
            "active_nav": "home",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/partials/status-live", response_class=HTMLResponse)
async def partial_status_live(request: Request):
    """HTMX partial refreshing the live service status widget."""
    portal = await get_public_portal(force_refresh=True)
    return templates.TemplateResponse(
        request=request,
        name="partials/status_widget.html",
        context={"portal": portal},
    )


@router.get("/partials/search", response_class=HTMLResponse)
async def partial_search(request: Request, q: str = Query(default="")):
    """HTMX partial powering Ctrl+K quick search across public portal content."""
    portal = await get_public_portal()
    results = search_portal_items(portal, q)
    return templates.TemplateResponse(
        request=request,
        name="partials/search_results.html",
        context={"results": results, "query": q},
    )


async def _render_app_partial(
    request: Request,
    template_name: str,
    items_key: str,
    q: str,
    category: str,
):
    portal = await get_public_portal()
    apps = filter_pic_applications(portal, query=q, category=category)
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context={items_key: apps, "query": q, "selected_category": category},
    )


@router.get("/partials/pic-directory", response_class=HTMLResponse)
async def partial_pic_directory(
    request: Request,
    q: str = Query(default=""),
    category: str = Query(default="Semua"),
):
    """HTMX partial filtering the public Main & Backup PIC directory."""
    return await _render_app_partial(request, "partials/pic_cards.html", "pic_apps", q, category)


@router.get("/partials/aplikasi-catalog", response_class=HTMLResponse)
async def partial_aplikasi_catalog(
    request: Request,
    q: str = Query(default=""),
    category: str = Query(default="Semua"),
):
    """HTMX partial filtering the public Aplikasi catalog."""
    return await _render_app_partial(request, "partials/aplikasi_cards.html", "catalog_apps", q, category)


@router.get("/partials/kabar-list", response_class=HTMLResponse)
async def partial_kabar_list(
    request: Request,
    q: str = Query(default=""),
    category: str = Query(default="Semua"),
):
    """HTMX partial filtering Kabar & Edukasi articles."""
    portal = await get_public_portal()
    articles = filter_kabar_articles(portal, query=q, category=category)
    return templates.TemplateResponse(
        request=request,
        name="partials/kabar_cards.html",
        context={"articles": articles, "query": q, "selected_category": category},
    )


@router.get("/partials/status-page-live", response_class=HTMLResponse)
async def partial_status_page_live(request: Request):
    """HTMX partial refreshing the dedicated Status Layanan page."""
    portal = await get_public_portal(force_refresh=True)
    status_ctx = get_status_layanan_context(portal)
    return templates.TemplateResponse(
        request=request,
        name="partials/status_page_live.html",
        context={"portal": portal, **status_ctx},
    )


@router.get("/partials/maintenance-list", response_class=HTMLResponse)
async def partial_maintenance_list(
    request: Request,
    status: str = Query(default="Semua"),
    q: str = Query(default=""),
):
    """HTMX partial filtering maintenance schedules by status and keyword."""
    portal = await get_public_portal()
    schedules = filter_maintenance_schedules(portal, status=status, query=q)
    return templates.TemplateResponse(
        request=request,
        name="partials/maintenance_cards.html",
        context={"schedules": schedules, "selected_status": status, "query": q},
    )


def _subpage_stub(request: Request, title: str, section: str, active_nav: str, description: str):
    return templates.TemplateResponse(
        request=request,
        name="public/coming_soon.html",
        context={
            "page_title": title,
            "section_label": section,
            "description": description,
            "active_nav": active_nav,
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


_TENTANG_TEMPLATES: dict[str, str] = {
    "profil-divisi": "public/tentang/profil_divisi.html",
    "peran-dan-tata-kelola": "public/tentang/peran_dan_tata_kelola.html",
    "tim-dan-pic": "public/tentang/tim_dan_pic.html",
}


@router.get("/tentang/{slug}", response_class=HTMLResponse)
async def tentang_subpage(request: Request, slug: str):
    if slug in _TENTANG_TEMPLATES:
        portal = await get_public_portal()
        context: dict = {
            "portal": portal,
            "active_nav": "tentang",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        }
        if slug == "profil-divisi":
            context["profile"] = portal["division_profile"]
        elif slug == "peran-dan-tata-kelola":
            context["governance"] = portal["service_governance"]
        elif slug == "tim-dan-pic":
            context.update(
                {
                    "pic_apps": filter_pic_applications(portal),
                    "categories": PIC_DIRECTORY_CATEGORIES,
                    "selected_category": "Semua",
                    "query": "",
                    "total_apps": len(portal.get("applications", [])),
                }
            )
        return templates.TemplateResponse(
            request=request,
            name=_TENTANG_TEMPLATES[slug],
            context=context,
        )

    raise HTTPException(status_code=404, detail="Halaman Tentang Kami tidak ditemukan")


@router.get("/layanan/{slug}", response_class=HTMLResponse)
async def layanan_subpage(request: Request, slug: str):
    portal = await get_public_portal()
    pillar = (portal.get("service_pillars") or {}).get(slug)
    if pillar:
        return templates.TemplateResponse(
            request=request,
            name=pillar.get("template", "public/layanan/pilar_detail.html"),
            context={
                "portal": portal,
                "pillar": pillar,
                "active_nav": "layanan",
                "is_public_portal": True,
                "current_user": get_current_user(request),
            },
        )

    titles = {
        "keandalan-dan-uptime": ("Keandalan & Uptime Layanan", "Monitoring kesehatan aplikasi, backup & restore, Multi DC, dan target High Up Time 99,9%."),
        "dukungan-operasional": ("Dukungan Operasional & SLA", "Pencatatan tiket Remedy, investigasi AOD, serta eskalasi terukur L1–L3 dan RCA."),
        "kapasitas-infrastruktur": ("Kapasitas & Infrastruktur", "Capacity & performance management serta evaluasi server/storage sebelum periode puncak."),
        "tata-kelola-handover": ("Tata Kelola & Handover OTI", "Checklist kesiapan operasional APP/SVM dan pengelolaan inisiatif OFI."),
    }
    title, desc = titles.get(slug, ("Layanan Kami", "Pilar layanan Dept. IT DCP — Divisi IT Application Services."))
    return _subpage_stub(request, title, "Layer 2 · 5 Pilar Layanan", "layanan", desc)


@router.get("/aplikasi", response_class=HTMLResponse)
async def aplikasi_catalog(request: Request):
    """Render Layer 2 Katalog Induk Aplikasi Bisnis & Korporasi."""
    portal = await get_public_portal()
    catalog_apps = filter_pic_applications(portal)
    normal_count = sum(1 for a in catalog_apps if a.get("status_variant", "success") == "success")
    return templates.TemplateResponse(
        request=request,
        name="public/aplikasi/katalog.html",
        context={
            "portal": portal,
            "catalog_apps": catalog_apps,
            "categories": PIC_DIRECTORY_CATEGORIES,
            "selected_category": "Semua",
            "query": "",
            "total_apps": len(catalog_apps),
            "normal_count": normal_count,
            "active_nav": "aplikasi",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/aplikasi/{slug}", response_class=HTMLResponse)
async def aplikasi_detail(request: Request, slug: str):
    """Render Layer 2 Halaman Detail Aplikasi."""
    portal = await get_public_portal()
    ctx = get_app_detail_context(portal, slug)
    if not ctx:
        raise HTTPException(status_code=404, detail="Aplikasi tidak ditemukan")
    return templates.TemplateResponse(
        request=request,
        name="public/aplikasi/detail.html",
        context={
            "portal": portal,
            **ctx,
            "active_nav": "aplikasi",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/kabar", response_class=HTMLResponse)
async def kabar_list(request: Request):
    """Render Layer 2 Daftar Kabar, Pengumuman & Edukasi."""
    portal = await get_public_portal()
    articles = filter_kabar_articles(portal)
    return templates.TemplateResponse(
        request=request,
        name="public/kabar/index.html",
        context={
            "portal": portal,
            "articles": articles,
            "categories": KABAR_CATEGORIES,
            "selected_category": "Semua",
            "query": "",
            "total_articles": len(articles),
            "active_nav": "kabar",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/kabar/{slug}", response_class=HTMLResponse)
async def kabar_detail(request: Request, slug: str):
    """Render Layer 2 Detail Artikel Kabar & Edukasi."""
    portal = await get_public_portal()
    ctx = get_kabar_article_context(portal, slug)
    if not ctx:
        raise HTTPException(status_code=404, detail="Artikel tidak ditemukan")
    return templates.TemplateResponse(
        request=request,
        name="public/kabar/detail.html",
        context={
            "portal": portal,
            **ctx,
            "active_nav": "kabar",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/status-layanan", response_class=HTMLResponse)
async def status_layanan(request: Request):
    """Render Layer 2 Status Layanan Aplikasi."""
    portal = await get_public_portal()
    status_ctx = get_status_layanan_context(portal)
    return templates.TemplateResponse(
        request=request,
        name="public/kabar/status_layanan.html",
        context={
            "portal": portal,
            **status_ctx,
            "active_nav": "kabar",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/jadwal-pemeliharaan", response_class=HTMLResponse)
async def jadwal_pemeliharaan(request: Request):
    """Render Layer 2 Jadwal Pemeliharaan Terjadwal."""
    portal = await get_public_portal()
    schedules = filter_maintenance_schedules(portal)
    upcoming_count = sum(1 for s in schedules if s.get("status") != "Selesai")
    return templates.TemplateResponse(
        request=request,
        name="public/kabar/jadwal_pemeliharaan.html",
        context={
            "portal": portal,
            "schedules": schedules,
            "status_options": MAINTENANCE_FILTER_OPTIONS,
            "selected_status": "Semua",
            "query": "",
            "upcoming_count": upcoming_count,
            "active_nav": "kabar",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/bantuan", response_class=HTMLResponse)
async def bantuan_page(request: Request):
    """Render Layer 2 unified Bantuan page (FAQ, Telepon & Email)."""
    portal = await get_public_portal()
    return templates.TemplateResponse(
        request=request,
        name="public/bantuan/index.html",
        context={
            "portal": portal,
            "help": portal["help_center"],
            "active_nav": "bantuan",
            "is_public_portal": True,
            "current_user": get_current_user(request),
        },
    )


@router.get("/bantuan/{slug}")
async def bantuan_subpage(slug: str):
    if slug in {"alur-layanan", "faq", "kontak"}:
        return RedirectResponse(url="/bantuan", status_code=307)
    raise HTTPException(status_code=404, detail="Halaman Bantuan tidak ditemukan")
