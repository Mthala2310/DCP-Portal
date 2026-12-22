"""Async HTTPX client for Google Apps Script and static public portal information."""

from datetime import datetime
import json
from typing import Any, Optional

import httpx

from core.cache import cache
from core.config import get_settings


def _default_public_portal_data() -> dict[str, Any]:
    """Structured public portal blueprint matching Project Hub v3.0 & Stitch v3_DCS."""
    return {
        "last_updated": "-",
        "hero_slides": [
            {
                "id": 0,
                "badge": "Portal Dept. IT DCP · Divisi IT APS",
                "headline": "Menjaga Setiap Transaksi Bisnis Tetap Lancar, Aman, dan Tanpa Henti.",
                "subtitle": (
                    "Portal resmi Departemen IT Delivery Channel, Payment & Integration System (DCP) — "
                    "Divisi IT Application Services BNI untuk status layanan, jadwal rilis, dan dukungan tim."
                ),
                "image": "/static/images/hero/hero_dcs_collaboration.webp",
                "image_alt": "Tim Dept. IT DCP Divisi IT Application Services BNI menjaga keandalan sistem",
                "primary_cta": {"label": "Jelajahi Layanan Kami", "href": "#katalog-aplikasi"},
                "secondary_cta": {"label": "Komitmen Layanan", "href": "#komitmen-layanan"},
            },
            {
                "id": 1,
                "badge": "Rilis & Pembaruan Terencana",
                "headline": "Pembaruan Layanan Berkelanjutan untuk Mendukung Pertumbuhan Bisnis.",
                "subtitle": (
                    "Setiap promosi CR, MR, dan IR melewati pengujian Non-Prod dan validasi jadwal ketat "
                    "agar fitur baru hadir tanpa mengganggu aktivitas nasabah."
                ),
                "image": "/static/images/hero/hero_dcs_collaboration.webp",
                "image_alt": "Pengujian terencana sebelum promosi layanan aplikasi bisnis",
                "primary_cta": {"label": "Pelajari Pilar Rilis", "href": "/layanan/rilis-dan-pembaruan"},
                "secondary_cta": {"label": "Lihat Kabar Rilis", "href": "#kabar-status"},
            },
            {
                "id": 2,
                "badge": "Transparansi Jadwal & PIC",
                "headline": "Transparansi Jadwal Rilis & Pemeliharaan Terjadwal di Satu Portal.",
                "subtitle": (
                    "Pantau jendela pemeliharaan sistem WIB, ringkasan dampak layanan, dan direktori "
                    "PIC aplikasi secara langsung."
                ),
                "image": "/static/images/hero/hero_dcs_collaboration.webp",
                "image_alt": "Koordinasi jadwal pemeliharaan dan direktori PIC aplikasi Dept. IT DCP",
                "primary_cta": {"label": "Jadwal Maintenance", "href": "/jadwal-pemeliharaan"},
                "secondary_cta": {"label": "Direktori PIC", "href": "/tentang/tim-dan-pic"},
            },
        ],
        "quick_links": [
            {
                "title": "Katalog Aplikasi",
                "subtitle": "Jelajahi 6 aplikasi bisnis utama beserta fitur dan model dukungannya.",
                "icon": "apps",
                "href": "/aplikasi",
                "cta_label": "Selengkapnya",
            },
            {
                "title": "Kabar & Pengumuman",
                "subtitle": "Info rilis fitur terbaru, jadwal pemeliharaan, dan panduan layanan.",
                "icon": "newspaper",
                "href": "/kabar",
                "cta_label": "Baca Kabar",
            },
            {
                "title": "Jadwal Pemeliharaan",
                "subtitle": "Pantau agenda pemeliharaan sistem WIB dan dampaknya bagi pengguna.",
                "icon": "calendar_month",
                "href": "/jadwal-pemeliharaan",
                "cta_label": "Lihat Jadwal",
            },
            {
                "title": "Status Layanan",
                "subtitle": "Ringkasan kondisi operasional seluruh layanan aplikasi Dept. IT DCP.",
                "icon": "fact_check",
                "href": "/status-layanan",
                "cta_label": "Cek Status",
            },
            {
                "title": "Direktori PIC",
                "subtitle": "Temukan kontak PIC penanggung jawab untuk setiap aplikasi layanan.",
                "icon": "contact_page",
                "href": "/tentang/tim-dan-pic",
                "cta_label": "Lihat Kontak",
            },
            {
                "title": "Bantuan & FAQ",
                "subtitle": "Jawaban pertanyaan umum, nomor telepon, dan email resmi divisi.",
                "icon": "support_agent",
                "href": "/bantuan",
                "cta_label": "Buka Bantuan",
            },
            {
                "title": "Tata Kelola ITIL",
                "subtitle": "Pelajari mandat Dept. IT DCP dan 8 pilar IT Basic Operation.",
                "icon": "account_tree",
                "href": "/tentang/peran-dan-tata-kelola",
                "cta_label": "Pelajari",
            },
        ],
        "applications": [
            {
                "slug": "bnidirect-cash",
                "name": "BNIdirect Cash",
                "category": "Wholesale",
                "directory_category": "Wholesale",
                "support_model": "Inhouse & Vendor",
                "short_label": "Cash Management Korporasi & Pembayaran Massal",
                "summary": (
                    "Platform cash management korporasi untuk pembayaran massal, manajemen likuiditas, "
                    "pajak MPN G3, dan otorisasi bertingkat."
                ),
                "image": "/static/images/aplikasi/app_bnidirect_cash.webp",
                "image_alt": "BNIdirect Cash untuk pengelolaan kas korporasi",
                "status": 'Status belum tersedia',
                "status_variant": 'unknown',
                "main_pic": 'Belum tersedia',
                "backup_pic": 'Belum tersedia',
                "href": "/aplikasi/bnidirect-cash",
            },
            {
                "slug": "bnidirect-bisnis",
                "name": "BNIdirect Bisnis",
                "category": "UMKM",
                "directory_category": "UMKM",
                "support_model": "Inhouse",
                "short_label": "Perbankan Bisnis UMKM & Single Otorisasi",
                "summary": (
                    "Solusi perbankan bisnis praktis bagi UMKM dengan otorisasi tunggal, rekap finansial "
                    "instan, dan transfer B2B cepat."
                ),
                "image": "/static/images/aplikasi/app_bnidirect_bisnis.webp",
                "image_alt": "BNIdirect Bisnis untuk pelaku UMKM",
                "status": 'Status belum tersedia',
                "status_variant": 'unknown',
                "main_pic": 'Belum tersedia',
                "backup_pic": 'Belum tersedia',
                "href": "/aplikasi/bnidirect-bisnis",
            },
            {
                "slug": "bnidirect-ecosystem",
                "name": "Ekosistem BNIdirect",
                "category": "Trade & Supply Chain",
                "directory_category": "Trade & Garansi",
                "support_model": "Inhouse & Vendor",
                "short_label": "Supply Chain MT940, Receivables & Trade FX",
                "summary": (
                    "Layanan terintegrasi Supply Chain MT940, Receivables Virtual Account, Trade Finance "
                    "LC/SKBDN, dan transaksi FX real-time."
                ),
                "image": "/static/images/aplikasi/app_ecosystem.webp",
                "image_alt": "Ekosistem BNIdirect Supply Chain dan Trade",
                "status": 'Status belum tersedia',
                "status_variant": 'unknown',
                "main_pic": 'Belum tersedia',
                "backup_pic": 'Belum tersedia',
                "href": "/aplikasi/bnidirect-ecosystem",
            },
            {
                "slug": "xpora",
                "name": "BNI Xpora",
                "category": "Ekspor UMKM",
                "directory_category": "UMKM",
                "support_model": "Vendor",
                "short_label": "Portal Ekspor UMKM & Business Matching Global",
                "summary": (
                    "Portal akselerasi UMKM ekspor dengan asesmen level bisnis, business matching pembeli "
                    "global, dan akses pendanaan."
                ),
                "image": "/static/images/aplikasi/app_xpora.webp",
                "image_alt": "BNI Xpora mendukung UMKM go global",
                "status": 'Status belum tersedia',
                "status_variant": 'unknown',
                "main_pic": 'Belum tersedia',
                "backup_pic": 'Belum tersedia',
                "href": "/aplikasi/xpora",
            },
            {
                "slug": "gb-online",
                "name": "GB Online",
                "category": "Trade & Garansi",
                "directory_category": "Trade & Garansi",
                "support_model": "Inhouse",
                "short_label": "Penerbitan & Verifikasi Bank Garansi Digital",
                "summary": (
                    "Sistem penerbitan, verifikasi keaslian sertifikat, dan pelacakan Bank Garansi secara "
                    "digital dan transparan."
                ),
                "image": "/static/images/aplikasi/app_gb_online.webp",
                "image_alt": "GB Online untuk garansi bank digital",
                "status": 'Status belum tersedia',
                "status_variant": 'unknown',
                "main_pic": 'Belum tersedia',
                "backup_pic": 'Belum tersedia',
                "href": "/aplikasi/gb-online",
            },
            {
                "slug": "cxo-dan-dashboard",
                "name": "CXO & Dashboard",
                "category": "Operasional",
                "directory_category": "Operasional",
                "support_model": "Inhouse",
                "short_label": "Pelaporan Kanal CXO, Dashboard BG, BPJS & EDC",
                "summary": (
                    "Visibilitas operasional dan pelaporan kanal layanan mencakup CXO, Dashboard BG, "
                    "Dashboard BPJS, dan EDC."
                ),
                "image": "/static/images/aplikasi/app_cxo_dashboard.webp",
                "image_alt": "CXO dan Dashboard Layanan Operasional",
                "status": 'Status belum tersedia',
                "status_variant": 'unknown',
                "main_pic": 'Belum tersedia',
                "backup_pic": 'Belum tersedia',
                "href": "/aplikasi/cxo-dan-dashboard",
            },
        ],
        "capabilities": [
            {
                "id": 0,
                "tab_label": "Rilis & Pembaruan",
                "title": "Pembaruan Terencana Tanpa Mengganggu Bisnis",
                "description": (
                    "Setiap perubahan aplikasi (CR, MR, IR, patching, hingga upgrade) melewati Release "
                    "Control Board (RCB) dan pengujian Non-Prod agar sistem Production tetap stabil."
                ),
                "highlights": [
                    "Penguatan RCB Process serta test planning & execution untuk meminimalkan defect rate.",
                    "Testing Automation guna mempercepat kesiapan produk menuju Production.",
                    "Koordinasi jadwal pemeliharaan, Berita Acara Deployment, dan Post-Implementation Review.",
                ],
                "cta_label": "Pelajari Pilar Rilis & Pembaruan",
                "cta_href": "/layanan/rilis-dan-pembaruan",
            },
            {
                "id": 1,
                "tab_label": "Keandalan & Uptime",
                "title": "Menjaga Target High Up Time 99,9% Setiap Saat",
                "description": (
                    "Tim Dept. IT DCP menjaga aplikasi bisnis tetap reliable, available, scalable, dan Multi DC "
                    "dengan operasi berkelanjutan 24×7 dan downtime kurang dari 8 jam 47 menit per tahun."
                ),
                "highlights": [
                    "Monitoring & alerting real-time untuk server, aplikasi, jaringan, dan database.",
                    "Backup harian/mingguan, uji restore berkala, serta kesiapan Multi DC & DRC.",
                    "Penguatan Preventive Maintenance, security patching, dan kultur 3S (Selalu Siap Siaga).",
                ],
                "cta_label": "Pelajari Pilar Keandalan & Uptime",
                "cta_href": "/layanan/keandalan-dan-uptime",
            },
            {
                "id": 2,
                "tab_label": "Dukungan Operasional SLA",
                "title": "Penanganan Kendala Cepat dan Terukur",
                "description": (
                    "Setiap tiket operasional dan Service Request dicatat terpusat dengan klasifikasi "
                    "prioritas yang jelas dan komitmen SLA yang terukur."
                ),
                "highlights": [
                    "Eskalasi berjenjang L1 hingga L2/L3 dan vendor dengan PIC terdefinisi.",
                    "Pemantauan usia tiket terbuka dan pemenuhan SLA BNIdirect harian.",
                    "Dokumentasi solusi untuk mencegah insiden berulang (OFI).",
                ],
                "cta_label": "Pelajari Pilar Dukungan Operasional",
                "cta_href": "/layanan/dukungan-operasional",
            },
            {
                "id": 3,
                "tab_label": "Kapasitas Infrastruktur",
                "title": "Siap Tumbuh Mengikuti Lonjakan Transaksi",
                "description": (
                    "Analisis tren volume transaksi dan pertumbuhan pengguna aktif memastikan kapasitas "
                    "server dan storage selalu siap sebelum periode puncak."
                ),
                "highlights": [
                    "Evaluasi utilisasi CPU, Memory, dan Storage berbasis ambang batas aman.",
                    "Perencanaan ekspansi kapasitas sebelum lonjakan transaksi musiman.",
                    "Kesiapan handover operasional aplikasi baru (APP & SVM tracks).",
                ],
                "cta_label": "Pelajari Pilar Kapasitas Infrastruktur",
                "cta_href": "/layanan/kapasitas-infrastruktur",
            },
        ],
        "spotlight_image": "/static/images/layanan/spotlight_release.webp",
        "spotlight_image_alt": "Ilustrasi tata kelola layanan aplikasi Dept. IT DCP",
        "commitment_highlights": [
            {
                "metric": "99,9%",
                "title": "Target High Up Time",
                "description": (
                    "Batasan sistem down time < 8 jam 47 menit per tahun didukung arsitektur Multi DC & DRC."
                ),
                "href": "/layanan/keandalan-dan-uptime",
                "link_label": "Keandalan & Uptime",
            },
            {
                "metric": "24×7",
                "title": "Kesiagaan Insiden Kritis",
                "description": (
                    "Penerapan kultur 3S (Selalu Siap Siaga) & 3C bersama unit bisnis untuk menjaga kontinuitas."
                ),
                "href": "/tentang/profil-divisi",
                "link_label": "Profil & Kultur 3S",
            },
            {
                "metric": "L1–L3",
                "title": "Eskalasi Terukur SLA",
                "description": (
                    "Penanganan tiket Remedy terstruktur melalui diagnostik AOD hingga Root Cause Analysis."
                ),
                "href": "/layanan/dukungan-operasional",
                "link_label": "Dukungan Operasional",
            },
            {
                "metric": "RCB & OTI",
                "title": "Pengawalan Rilis Terstandar",
                "description": (
                    "Validasi jadwal rilis, pengujian Non-Prod, serta checklist kesiapan operasional APP & SVM."
                ),
                "href": "/layanan/rilis-dan-pembaruan",
                "link_label": "Rilis & Pembaruan",
            },
        ],
        "news_tabs": [
            {
                "id": 0,
                "key": "all",
                "label": "Info Rilis",
                "items": [],
            },
            {
                "id": 1,
                "key": "maintenance",
                "label": "Jadwal Pemeliharaan",
                "items": [],
            },
            {
                "id": 2,
                "key": "education",
                "label": "Tips & Edukasi",
                "items": [],
            },
        ],
        "division_profile": {
            "eyebrow": "Tentang Kami · Divisi IT APS · Dept. IT DCP",
            "headline": "Garda Terdepan Keandalan Aplikasi Layanan Bisnis & Korporasi",
            "lead": (
                "Departemen IT Delivery Channel, Payment & Integration System (DCP) berada di bawah "
                "naungan Divisi IT Application Services (APS) BNI—berperan mengelola risiko, stabilitas, "
                "dan kualitas layanan digital dengan pilar Culture, High Up Time 99,9%, & Global Competency."
            ),
            "split": {
                "eyebrow": "Departemen IT Delivery Channel, Payment & Integration System",
                "title": "Menjembatani Aspirasi Bisnis dan Ketangguhan Operasional IT APS",
                "image": "/static/images/tentang/profil_divisi_team.webp",
                "image_alt": "Tim Dept. IT DCP Divisi IT Application Services BNI berdiskusi tata kelola",
                "paragraphs": [
                    (
                        "Divisi IT Application Services (APS) memiliki 5 departemen—4 departemen pengelola "
                        "aplikasi dan 1 fungsi pendukung. Departemen IT DCP memikul mandat mengawasi proses "
                        "deployment, memantau kinerja, mengoptimalkan sumber daya, menyusun strategi business "
                        "continuity, serta mengembangkan sistem monitoring dan otomasi."
                    ),
                    (
                        "Strategi operasional kami diturunkan dari BNI Strategic Objectives melalui adopsi "
                        "BNI RACE Culture (Risk, Agile, Collaboration, Execution) untuk menjaga layanan bisnis "
                        "BNI tetap andal, tersedia, skalabel, dan Multi DC selama 24×7."
                    ),
                ],
                "stats": [
                    {"value": "99,9%*", "label": "Target High Up Time", "highlight": True},
                    {"value": "24×7", "label": "Continuous Operation", "highlight": False},
                    {"value": "5 Dept.", "label": "Divisi IT APS – BNI", "highlight": False},
                ],
                "footnote": "* System Down Time < 8 jam 47 menit / tahun",
            },
            "values_eyebrow": "Strategi Divisi IT Application Services (BNI RACE Culture)",
            "values_title": "Memperkuat Layanan Digital BNI dengan 4 Pilar Strategis",
            "core_values": [
                {
                    "icon": "diversity_3",
                    "title": "Culture",
                    "points": [
                        "Menjadikan Kultur 3S (Selalu Siap Siaga) untuk menjaga system up time.",
                        "Penguatan 3C (Communication, Collaboration, Coordination) dengan Unit Bisnis.",
                        "Melakukan Incident Table Top Exercise secara reguler.",
                    ],
                },
                {
                    "icon": "workspace_premium",
                    "title": "Competency",
                    "points": [
                        "Meningkatkan kecakapan individu melalui Global Professional Certification.",
                        "Menerapkan teknik coaching dengan rasio 1 coach untuk 3 team member.",
                        "Peningkatan Soft Skills, Problem Solving, Critical Thinking & Communication.",
                    ],
                },
                {
                    "icon": "fact_check",
                    "title": "RCB & Testing",
                    "points": [
                        "Penguatan Release Control Board (RCB) Process menjaga stabilitas Production.",
                        "Intensifikasi Testing Automation mempercepat product time to market.",
                        "Penguatan test planning & execution untuk meminimalkan defect rate.",
                    ],
                },
                {
                    "icon": "rocket_launch",
                    "title": "High Up Time 99,9%*",
                    "points": [
                        "Menjadikan aplikasi bisnis BNI Highly Reliable, Available, Scalable & Multi DC.",
                        "Memastikan kecukupan tim menjalankan continuous operation 24×7.",
                        "Penguatan Preventive Maintenance & percepatan SLA Incident Handling.",
                    ],
                },
            ],
            "explore_eyebrow": "Eksplorasi Lebih Lanjut",
            "explore_title": "Kenali Peran Departemen & Tim Kami",
            "explore_cards": [
                {
                    "icon": "account_tree",
                    "title": "Peran & Tata Kelola",
                    "description": (
                        "5 mandat utama Departemen IT DCP, siklus layanan ITIL, dan 8 pilar IT Basic "
                        "Operation."
                    ),
                    "cta_label": "Buka Halaman",
                    "href": "/tentang/peran-dan-tata-kelola",
                },
                {
                    "icon": "groups",
                    "title": "Tim & Direktori PIC",
                    "description": (
                        "Cari PIC penanggung jawab berdasarkan nama aplikasi maupun kategori layanan bisnis."
                    ),
                    "cta_label": "Lihat Direktori",
                    "href": "/tentang/tim-dan-pic",
                },
            ],
        },
        "service_governance": {
            "eyebrow": "Tata Kelola Layanan · Dept. IT DCP (Divisi IT APS)",
            "headline": "Mandat Departemen DCP & Siklus Layanan ITIL yang Terukur",
            "lead": (
                "Departemen IT Delivery Channel, Payment & Integration System (DCP) menerjemahkan tata "
                "kelola ITIL menjadi pengawasan deployment, pemantauan kinerja, optimasi sumber daya, dan "
                "operasi harian berstandar SLA."
            ),
            "lifecycle_eyebrow": "Alur Siklus Hidup Layanan (ITIL)",
            "lifecycle_title": "Service Strategy → Service Transition → Service Operation → Continual Improvement",
            "lifecycle_badge": "Siklus Berkelanjutan",
            "phases": [
                {
                    "badge": "Fase 1",
                    "icon": "architecture",
                    "title": "Service Strategy",
                    "subtitle": "Kapasitas & Business Continuity",
                    "description": (
                        "Menyusun strategi business continuity Multi DC serta mengevaluasi kapasitas "
                        "server, storage, dan kinerja agar siap menghadapi pertumbuhan transaksi."
                    ),
                    "focus": "Fokus: Optimasi & Continuity",
                    "footer_icon": "arrow_forward",
                },
                {
                    "badge": "Fase 2",
                    "icon": "rocket_launch",
                    "title": "Service Transition",
                    "subtitle": "RCB, Rilis & Handover OTI",
                    "description": (
                        "Mengawal pengawasan deployment melalui proses Release Control Board (RCB), test "
                        "planning Non-Prod, Berita Acara, dan kesiapan handover OTI (APP & SVM)."
                    ),
                    "focus": "Fokus: RCB & Deployment",
                    "footer_icon": "arrow_forward",
                },
                {
                    "badge": "Fase 3",
                    "icon": "support_agent",
                    "title": "Service Operation",
                    "subtitle": "Operasional 24×7 & SLA/OLA",
                    "description": (
                        "Menjalankan monitoring real-time, backup/restore, security patching, user support, "
                        "dan penanganan insiden berjenjang L1–L3 sesuai komitmen SLA."
                    ),
                    "focus": "Fokus: High Up Time 99,9%",
                    "footer_icon": "arrow_forward",
                },
                {
                    "badge": "Fase 4",
                    "icon": "trending_up",
                    "title": "Continual Improvement",
                    "subtitle": "Otomasi, RCA & OFI",
                    "description": (
                        "Mengembangkan otomasi monitoring, evaluasi Post-Implementation Review, dokumen "
                        "Root Cause Analysis (RCA), dan perbaikan layanan jangka panjang."
                    ),
                    "focus": "Fokus: Otomasi & OFI",
                    "footer_icon": "restart_alt",
                },
            ],
            "split": {
                "image": "/static/images/layanan/spotlight_release.webp",
                "image_alt": "Ilustrasi mandat dan tata kelola Dept. IT DCP Divisi IT APS",
                "eyebrow": "Mandat Resmi Departemen IT DCP",
                "title": "Lima Tanggung Jawab Inti Departemen Delivery Channel, Payment & Integration",
                "description": (
                    "Sebagai salah satu departemen pengelola layanan strategis di Divisi IT APS, Dept. IT "
                    "DCP menjaga risiko, stabilitas, dan kualitas layanan melalui lima mandat utama:"
                ),
                "mandates": [
                    "Pengawasan proses deployment agar perubahan Production aman dan tervalidasi.",
                    "Pemantauan kinerja aplikasi, server, jaringan, dan database secara berkelanjutan.",
                    "Optimasi sumber daya untuk menjaga performa dan efisiensi kapasitas sistem.",
                    "Menyusun strategi business continuity demi ketersediaan layanan Multi DC.",
                    "Pengembangan sistem monitoring dan otomasi operasional apabila diperlukan.",
                ],
                "cards": [
                    {
                        "icon": "person_check",
                        "title": "Direktori PIC Aplikasi",
                        "description": (
                            "Setiap aplikasi memiliki Main & Backup PIC agar koordinasi rilis dan "
                            "eskalasi lintas unit berjalan cepat."
                        ),
                        "cta_label": "Lihat Direktori PIC",
                        "href": "/tentang/tim-dan-pic",
                    },
                    {
                        "icon": "fact_check",
                        "title": "Standar Kesiapan OTI",
                        "description": (
                            "Checklist dua jalur (APP & SVM) memverifikasi dokumentasi, monitoring, "
                            "dan prosedur darurat sebelum aplikasi beroperasi penuh."
                        ),
                        "cta_label": "Pelajari Handover OTI",
                        "href": "/layanan/tata-kelola-handover",
                    },
                ],
            },
            "basic_ops_eyebrow": "IT Basic Operation · Divisi IT APS",
            "basic_ops_title": "Delapan Fungsi Operasional Dasar yang Dijalankan Tim",
            "basic_operations": [
                {
                    "num": "01",
                    "icon": "sensors",
                    "title": "Monitoring & Alerting",
                    "points": [
                        "Memantau server, aplikasi, jaringan, dan database secara real-time.",
                        "Menindaklanjuti alert untuk mencegah gangguan lebih besar.",
                    ],
                    "href": "/layanan/keandalan-dan-uptime",
                },
                {
                    "num": "02",
                    "icon": "report_problem",
                    "title": "Incident Management",
                    "points": [
                        "Menerima, mencatat, mengklasifikasikan, dan menyelesaikan incident.",
                        "Melakukan eskalasi sesuai komitmen SLA/OLA.",
                    ],
                    "href": "/layanan/dukungan-operasional",
                },
                {
                    "num": "03",
                    "icon": "published_with_changes",
                    "title": "Change Management",
                    "points": [
                        "Mengelola perubahan operasional terjadwal maupun darurat (patching, upgrade, konfigurasi).",
                    ],
                    "href": "/layanan/rilis-dan-pembaruan",
                },
                {
                    "num": "04",
                    "icon": "support_agent",
                    "title": "User Support",
                    "points": [
                        "Menangani permintaan bantuan (service request) dan kendala pengguna bisnis.",
                    ],
                    "href": "/layanan/dukungan-operasional",
                },
                {
                    "num": "05",
                    "icon": "backup",
                    "title": "Backup & Restore",
                    "points": [
                        "Menjalankan backup harian dan mingguan secara konsisten.",
                        "Menguji proses restore data secara berkala.",
                    ],
                    "href": "/layanan/keandalan-dan-uptime",
                },
                {
                    "num": "06",
                    "icon": "security",
                    "title": "Security Operations",
                    "points": [
                        "Patch keamanan rutin, pemantauan threat, dan respon insiden keamanan.",
                    ],
                    "href": "/layanan/keandalan-dan-uptime",
                },
                {
                    "num": "07",
                    "icon": "speed",
                    "title": "Capacity & Performance",
                    "points": [
                        "Memastikan sumber daya mencukupi dan kinerja sistem tetap optimal.",
                    ],
                    "href": "/layanan/kapasitas-infrastruktur",
                },
                {
                    "num": "08",
                    "icon": "description",
                    "title": "Documentation & Reporting",
                    "points": [
                        "Menyusun log harian operasional, laporan insiden, serta catatan perubahan.",
                    ],
                    "href": "/layanan/rilis-dan-pembaruan",
                },
            ],
        },
        "service_pillars": {
            "rilis-dan-pembaruan": {
                "slug": "rilis-dan-pembaruan",
                "nav_label": "Rilis & Pembaruan",
                "badge_icon": "rocket_launch",
                "badge": "Pilar 01 · Layanan Kami",
                "banner_image": "/static/images/kabar/news_release.webp",
                "banner_image_alt": "Layanan Rilis dan Pembaruan Aplikasi Dept. IT DCP",
                "headline": "Pembaruan Terencana Tanpa Mengganggu Bisnis",
                "lead": (
                    "Setiap rilis fitur baru dan pemeliharaan sistem dikawal melalui pengawasan deployment "
                    "Dept. IT DCP, validasi Release Control Board (RCB), serta evaluasi pasca-implementasi."
                ),
                "split": {
                    "image": "/static/images/layanan/spotlight_release.webp",
                    "image_alt": "Ilustrasi alur rilis terencana dan validasi kualitas Dept. IT DCP",
                    "eyebrow": "Mengapa Pengawasan Deployment & RCB Penting",
                    "title": "Kualitas Terjaga Sebelum Menyentuh Pengguna Akhir",
                    "paragraphs": [
                        (
                            "Setiap perubahan pada aplikasi delivery channel dan sistem pembayaran—baik Change "
                            "Request (CR), Maintenance Request (MR), Incident Request (IR), maupun operasional "
                            "patching, upgrade, dan konfigurasi—wajib melewati kesiapan yang teruji."
                        ),
                        (
                            "Tim Dept. IT DCP menjalankan penguatan proses Release Control Board (RCB), "
                            "test planning & execution Non-Prod, serta pemanfaatan Testing Automation untuk "
                            "menekan defect rate, mempercepat time to market, hingga menyusun catatan perubahan "
                            "dan Berita Acara Deployment resmi."
                        ),
                    ],
                    "highlights": [
                        "Validasi RCB Process",
                        "Test Plan & Automation",
                        "Patching, Log & BA Resmi",
                    ],
                },
                "steps_eyebrow": "Alur Kerja Rilis & Change Management",
                "steps_title": "Tiga Tahap Pengawalan Rilis & Pembaruan",
                "steps": [
                    {
                        "badge": "Step 1",
                        "icon": "fact_check",
                        "title": "Test Planning, Non-Prod & RCB",
                        "description": (
                            "Penguatan test planning, Testing Automation, dan validasi Release Control Board "
                            "(RCB) memastikan dokumen perubahan, konfigurasi Non-Prod, dan rencana rollback siap."
                        ),
                        "output": "Output: Persetujuan RCB & Jadwal",
                    },
                    {
                        "badge": "Step 2",
                        "icon": "cloud_upload",
                        "title": "Deployment, Patching & Upgrade",
                        "description": (
                            "Eksekusi promosi maupun perubahan operasional (patching, upgrade, konfigurasi) "
                            "di jendela waktu terjadwal atau darurat dengan pengawalan aktif PIC aplikasi."
                        ),
                        "output": "Output: Verifikasi Fungsi Live",
                    },
                    {
                        "badge": "Step 3",
                        "icon": "assignment_turned_in",
                        "title": "PIR, Log Perubahan & Berita Acara",
                        "description": (
                            "Pemantauan stabilitas pasca-rilis (Post-Implementation Review), penyusunan log "
                            "harian & catatan perubahan, serta Berita Acara Deployment resmi."
                        ),
                        "output": "Output: Berita Acara & Catatan",
                    },
                ],
                "faq_eyebrow": "Pertanyaan Umum",
                "faq_title": "FAQ Rilis & Pembaruan",
                "faqs": [
                    {
                        "question": "Apa peran Release Control Board (RCB) sebelum pembaruan dirilis?",
                        "answer": (
                            "RCB meninjau kelengkapan pengujian Non-Prod, dampak antar-aplikasi, serta kesiapan "
                            "rencana fallback guna menjaga kestabilan sistem Production sebelum perubahan disetujui."
                        ),
                    },
                    {
                        "question": "Kapan jendela rilis atau patching/upgrade biasanya dilakukan?",
                        "answer": (
                            "Perubahan yang berpotensi memengaruhi akses pengguna dijadwalkan di luar jam "
                            "sibuk transaksi (umumnya dini hari WIB) dan diumumkan lebih dulu di halaman "
                            "Jadwal Pemeliharaan."
                        ),
                    },
                    {
                        "question": "Apa yang terjadi jika ditemukan kendala saat promosi ke Production?",
                        "answer": (
                            "Setiap rencana rilis wajib memiliki prosedur fallback atau rollback yang telah "
                            "diuji. Tim PIC dan tim terkait segera memulihkan layanan agar transaksi bisnis tetap aman."
                        ),
                    },
                ],
                "cta": {
                    "eyebrow": "Dukungan Rilis & Jadwal",
                    "title": "Ingin Memantau Jadwal Rilis atau Berkoordinasi dengan PIC?",
                    "description": (
                        "Cek agenda pemeliharaan sistem WIB terkini atau temukan kontak PIC aplikasi "
                        "Departemen IT DCP — Divisi IT APS."
                    ),
                    "primary_label": "Lihat Jadwal Pemeliharaan",
                    "primary_href": "/jadwal-pemeliharaan",
                    "secondary_label": "Direktori Tim & PIC",
                    "secondary_href": "/tentang/tim-dan-pic",
                },
            },
            "keandalan-dan-uptime": {
                "slug": "keandalan-dan-uptime",
                "template": "public/layanan/keandalan_dan_uptime.html",
                "nav_label": "Keandalan & Uptime",
                "badge_icon": "shield",
                "badge": "Pilar 02 · Layanan Kami",
                "headline": "Menjaga Aplikasi Tetap Aktif Setiap Saat",
                "lead": (
                    "Dept. IT DCP menjaga aplikasi bisnis BNI tetap highly reliable, available, scalable, dan "
                    "Multi DC melalui monitoring real-time 24×7, kesiapan Backup & Restore, serta penguatan "
                    "Preventive Maintenance & Security Operations."
                ),
                "primary_cta": {"label": "Cek Status Layanan", "href": "/status-layanan"},
                "secondary_cta": {"label": "Lihat Tahapan Ketahanan", "href": "#siklus-ketahanan"},
                "hero_card": {
                    "image": "/static/images/kabar/news_maintenance.webp",
                    "image_alt": "Layanan Keandalan dan Uptime Aplikasi Dept. IT DCP Divisi IT APS",
                    "status_title": "Pemantauan Aktif",
                    "status_subtitle": "Siaga 24×7 · Kultur 3S & Multi DC",
                    "metric": "99,9%*",
                    "metric_note": "* Down time < 8 jam 47 menit / tahun",
                },
                "hero_strips": [
                    {
                        "icon": "monitoring",
                        "title": "Monitoring & Alerting",
                        "subtitle": "Pantau server, aplikasi, jaringan & DB real-time",
                    },
                    {
                        "icon": "backup",
                        "title": "Backup, Restore & Multi DC",
                        "subtitle": "Backup harian/mingguan & uji restore DRC berkala",
                    },
                    {
                        "icon": "security",
                        "title": "Security & Lifecycle Aset IT",
                        "subtitle": "Security patching, OS, DB & framework terukur",
                    },
                ],
                "split": {
                    "eyebrow": "Ketahanan Sistem Proaktif",
                    "title": "Deteksi Dini Sebelum Kendala Terasa oleh Pengguna",
                    "paragraphs": [
                        (
                            "Layanan delivery channel, pembayaran, dan integrasi seperti BNIdirect Cash, "
                            "BNIdirect Bisnis, Ekosistem Supply Chain, BNI Xpora, GB Online, hingga CXO "
                            "membutuhkan ketersediaan tinggi 99,9% sepanjang hari."
                        ),
                        (
                            "Berlandaskan strategi High Up Time Divisi IT APS dan program Maximize Uptime, "
                            "tim Dept. IT DCP menjalankan monitoring & alerting real-time, backup/restore "
                            "rutin, patch keamanan serta pemantauan threat, hingga peremajaan siklus hidup OS, "
                            "database, perangkat keras, dan framework."
                        ),
                    ],
                    "highlights": [
                        "Target High Up Time 99,9%*",
                        "Multi DC & Business Continuity",
                        "Security Operations & Preventive Maintenance",
                    ],
                    "specs": [
                        {"label": "Target Ketersediaan Tahunan", "value": "99,9%* (< 8 jam 47 mnt/thn)"},
                        {"label": "Arsitektur & Pemulihan", "value": "Multi DC · Backup & Restore Teruji"},
                    ],
                    "image": "/static/images/aplikasi/app_cxo_dashboard.webp",
                    "image_alt": "Ilustrasi pemantauan ketersediaan dan ketahanan layanan aplikasi Dept. IT DCP",
                    "callout_icon": "verified_user",
                    "callout_title": "Program Maximize Uptime & Business Continuity",
                    "callout_description": (
                        "Menjalankan Preventive Maintenance rutin, pembaruan komponen OS/DB/framework, serta "
                        "Incident Table Top Exercise reguler tanpa mengganggu jam sibuk transaksi bisnis."
                    ),
                },
                "timeline_eyebrow": "Pilar Ketahanan Layanan",
                "timeline_title": "Tiga Tahap Menjaga Ketersediaan Sistem",
                "timeline_lead": (
                    "Setiap langkah ketahanan dijalankan berkelanjutan dengan kecukupan tim continuous "
                    "operation 24×7 dan kultur 3S (Selalu Siap Siaga)."
                ),
                "commitment_box": {
                    "eyebrow": "Komitmen Operasional Dept. IT DCP",
                    "title": "Operasi 24×7 dengan Kultur 3S & Penanganan Alert Dini",
                    "description": (
                        "Setiap anomali atau alert infrastruktur segera ditindaklanjuti sebelum berkembang "
                        "menjadi gangguan transaksi nasabah."
                    ),
                },
                "steps": [
                    {
                        "badge": "Step 1",
                        "icon": "monitoring",
                        "title": "Monitoring & Alerting Real-Time",
                        "description": (
                            "Pemantauan proaktif 24×7 terhadap server, aplikasi, jaringan, database, serta "
                            "antrean transaksi agar potensi kendala tertangani sebelum berdampak luas."
                        ),
                        "output": "Output: Deteksi & Tindak Lanjut Alert",
                    },
                    {
                        "badge": "Step 2",
                        "icon": "backup",
                        "title": "Backup, Restore & Kesiapan Multi DC / DRC",
                        "description": (
                            "Menjalankan backup harian/mingguan, menguji proses restore data secara berkala, "
                            "serta menyusun strategi business continuity dan switchover DRC Multi DC."
                        ),
                        "output": "Output: Kesiapan Pemulihan Teruji",
                    },
                    {
                        "badge": "Step 3",
                        "icon": "system_update_alt",
                        "title": "Security Operations & Peremajaan Aset IT",
                        "description": (
                            "Eksekusi Preventive Maintenance mencakup security patching, pemantauan threat, "
                            "serta peremajaan siklus hidup OS, database, hardware, dan framework."
                        ),
                        "output": "Output: Sistem Aman & Bebas Risiko EOS",
                    },
                ],
                "faq_eyebrow": "Pertanyaan Umum",
                "faq_title": "FAQ Keandalan & Uptime",
                "faq_lead": (
                    "Jawaban ringkas mengenai target High Up Time 99,9%, pemantauan 24×7, uji backup & DRC, "
                    "serta peremajaan keamanan komponen sistem."
                ),
                "faqs": [
                    {
                        "question": "Apa arti target High Up Time 99,9% di layanan Divisi IT APS & Dept. IT DCP?",
                        "answer": (
                            "Target High Up Time 99,9% berarti batas total system down time dijaga kurang dari "
                            "8 jam 47 menit dalam satu tahun penuh melalui arsitektur Multi DC, operasi 24×7, "
                            "serta penguatan Preventive Maintenance."
                        ),
                    },
                    {
                        "question": "Bagaimana tim Dept. IT DCP menjaga keandalan sistem di luar jam kerja?",
                        "answer": (
                            "Monitoring & alerting berjalan terus-menerus 24×7 untuk memantau server, "
                            "aplikasi, jaringan, dan database, didukung kultur 3S (Selalu Siap Siaga) agar "
                            "alert kritis langsung ditindaklanjuti tanpa menunggu jam kantor."
                        ),
                    },
                    {
                        "question": "Mengapa backup, uji restore, serta patch OS/DB/keamanan dilakukan berkala?",
                        "answer": (
                            "Backup harian/mingguan yang disertai uji restore memastikan data selalu siap "
                            "dipulihkan saat darurat, sementara patch keamanan dan pembaruan komponen menutup "
                            "celah kerentanan maupun risiko end-of-support."
                        ),
                    },
                ],
                "cta": {
                    "eyebrow": "Pantau Kondisi Sistem Live",
                    "title": "Ingin Melihat Status Aplikasi Saat Ini atau Jadwal Preventive Maintenance?",
                    "description": (
                        "Buka Status Layanan dalam bahasa yang mudah dipahami pengguna bisnis atau cek "
                        "agenda pemeliharaan sistem WIB resmi."
                    ),
                    "primary_label": "Buka Status Layanan",
                    "primary_href": "/status-layanan",
                    "secondary_label": "Jadwal Pemeliharaan",
                    "secondary_href": "/jadwal-pemeliharaan",
                },
            },
            "dukungan-operasional": {
                "slug": "dukungan-operasional",
                "template": "public/layanan/dukungan_operasional.html",
                "nav_label": "Dukungan Operasional",
                "badge_icon": "support_agent",
                "badge": "Pilar 03 · Layanan Kami",
                "headline": "Penanganan Kendala Cepat dan Terukur",
                "lead": (
                    "Setiap laporan insiden dan User Support dicatat terpusat melalui Remedy oleh L1 "
                    "Command Center & Service Desk, diklasifikasikan berdasarkan tingkat severity, dan "
                    "dikawal Dept. IT DCP dengan eskalasi berjenjang L1 → L2 → L3 hingga selesai."
                ),
                "primary_cta": {"label": "Lihat Alur Eskalasi", "href": "#alur-eskalasi"},
                "secondary_cta": {"label": "Cek Klasifikasi SLA", "href": "#komitmen-sla"},
                "hero_banner": {
                    "image": "/static/images/hero/hero_dcs_collaboration.webp",
                    "image_alt": "Kolaborasi tim Dept. IT DCP dalam penanganan dukungan operasional",
                    "metrics": [
                        {
                            "icon": "confirmation_number",
                            "title": "Remedy & Log Terpusat",
                            "subtitle": "Pencatatan insiden, User Support & status transparan",
                        },
                        {
                            "icon": "speed",
                            "title": "< 15 Menit Respon",
                            "subtitle": "Triase insiden kritis 24×7 dengan kultur 3S",
                        },
                        {
                            "icon": "hub",
                            "title": "L1 → L2 → L3 & RCA",
                            "subtitle": "Diagnostik AOD & wajib RCA Severity 1–2",
                        },
                    ],
                },
                "stages_eyebrow": "Alur Penanganan Insiden · Divisi IT APS",
                "stages_title": "Alur Penanganan Tiket & Eskalasi Berjenjang",
                "stages": [
                    {
                        "id": 0,
                        "tab_label": "L1 · Remedy & Triase",
                        "badge": "Tahap 01 · Incident Logging & L1",
                        "title": "Pencatatan Terpusat Remedy & Validasi L1",
                        "description": (
                            "Laporan kendala dari nasabah, internal user, maupun alert otomatis monitoring "
                            "diterima L1 Layer (Command Center & Service Desk) dan dicatat ke sistem Remedy "
                            "beserta informasi dampak awal."
                        ),
                        "points": [
                            {
                                "title": "Incident Logging & User Support",
                                "detail": "Membedakan gangguan operasional (Incident) dari permintaan layanan rutin (SR).",
                            },
                            {
                                "title": "Notifikasi Main & Backup PIC",
                                "detail": "Tiket yang belum selesai di L1 langsung dieskalasikan dengan konteks lengkap.",
                            },
                        ],
                        "image": "/static/images/tentang/profil_divisi_team.webp",
                        "image_alt": "Tim Dept. IT DCP melakukan triase dan koordinasi tiket operasional",
                    },
                    {
                        "id": 1,
                        "tab_label": "L2 · Diagnostik AOD",
                        "badge": "Tahap 02 · L2 Layer & Source Control",
                        "title": "Investigasi L2 (IT APS, IFM, CISO) & Diagnostik AOD",
                        "description": (
                            "L2 Layer melakukan Categorization & Severity serta Application Diagnostic—meninjau "
                            "Process Flow, Message Exchange Flow, dan File Exchange Flow mengacu pada dokumen "
                            "AOD (Application Operations Design)."
                        ),
                        "points": [
                            {
                                "title": "Paralel Source Control & Testing",
                                "detail": "Cek konfigurasi antar-environment, dokumen PP, dan replikasi issue di Non-Prod bila perlu.",
                            },
                            {
                                "title": "Komunikasi Satu Pintu (3C)",
                                "detail": "Pelacakan usia tiket aktif agar resolusi tetap sesuai target SLA/OLA.",
                            },
                        ],
                        "image": "/static/images/aplikasi/app_bnidirect_cash.webp",
                        "image_alt": "Koordinasi diagnostik L2 lintas tim untuk layanan aplikasi bisnis",
                    },
                    {
                        "id": 2,
                        "tab_label": "L3 · Perbaikan & RCA",
                        "badge": "Tahap 03 · L3 Development, Stakeholder & RCA",
                        "title": "Debugging L3, Keputusan Failover & Wajib RCA",
                        "description": (
                            "Bila membutuhkan perbaikan kode, eskalasi diteruskan ke L3 Layer (Development) "
                            "untuk investigasi struktural. Secara paralel, All Stakeholder menerima laporan "
                            "status guna menyetujui mitigasi sementara, downtime, maupun failover."
                        ),
                        "points": [
                            {
                                "title": "Wajib RCA (Severity 1 & 2)",
                                "detail": "Setiap insiden Severity 1 dan 2 wajib menghasilkan dokumen Root Cause Analysis (RCA).",
                            },
                            {
                                "title": "Dokumentasi & Pencegahan (OFI)",
                                "detail": "Menyusun laporan insiden serta tindak lanjut permanen mencegah kendala berulang.",
                            },
                        ],
                        "image": "/static/images/aplikasi/app_ecosystem.webp",
                        "image_alt": "Verifikasi pemulihan dan evaluasi SLA layanan Dept. IT DCP",
                    },
                ],
                "priority_eyebrow": "Klasifikasi Severity & Prioritas",
                "priority_title": "Penanganan Tepat Sesuai Tingkat Dampak",
                "priority_paragraphs": [
                    (
                        "Tidak semua laporan memiliki tingkat urgensi yang sama. Melalui Categorization & "
                        "Severity di L2 Layer, Dept. IT DCP memisahkan gangguan kritis yang menghentikan "
                        "transaksi dari permintaan User Support atau konsultasi harian."
                    ),
                    (
                        "Setiap klasifikasi dilengkapi target respon dan eskalasi jelas menuju SLA resmi, "
                        "didukung pengawasan Main & Backup PIC serta dokumentasi RCA untuk insiden besar."
                    ),
                ],
                "priority_cards": [
                    {
                        "badge": "Severity 1",
                        "variant": "danger",
                        "icon": "emergency",
                        "title": "Insiden Kritis Layanan",
                        "description": (
                            "Gangguan berdampak luas yang menghentikan transaksi utama atau akses aplikasi "
                            "korporasi & UMKM."
                        ),
                        "target": "Respon: < 15 Menit (24×7) · Wajib RCA",
                    },
                    {
                        "badge": "Severity 2",
                        "variant": "warning",
                        "icon": "warning",
                        "title": "Gangguan Fitur Terbatas",
                        "description": (
                            "Kendala modul tertentu dengan proses alternatif sementara layanan inti tetap "
                            "berjalan."
                        ),
                        "target": "Respon: < 30 Menit · Wajib RCA",
                    },
                    {
                        "badge": "Service Request",
                        "variant": "primary",
                        "icon": "assignment",
                        "title": "User Support & Permintaan (SR/MR)",
                        "description": (
                            "Permintaan bantuan pengguna, penyesuaian konfigurasi operasional, dan dukungan "
                            "data terjadwal."
                        ),
                        "target": "Target: Sesuai Jadwal SLA SR",
                    },
                    {
                        "badge": "Konsultasi",
                        "variant": "success",
                        "icon": "forum",
                        "title": "Koordinasi Status & Fitur",
                        "description": (
                            "Klarifikasi alur transaksi, pengecekan AOD/otorisasi, serta konsultasi layanan "
                            "lintas unit."
                        ),
                        "target": "Target: Hari Kerja Sama (Same-Day)",
                    },
                ],
                "faq_eyebrow": "Pertanyaan Umum",
                "faq_title": "FAQ Dukungan Operasional",
                "faq_lead": (
                    "Informasi ringkas mengenai pencatatan Remedy, eskalasi L1–L3, dokumen RCA, dan jam "
                    "siaga tim Dept. IT DCP."
                ),
                "faqs": [
                    {
                        "question": "Informasi apa saja yang perlu disiapkan saat melapor kendala?",
                        "answer": (
                            "Sertakan nama aplikasi, waktu kejadian (WIB), tangkapan layar pesan kendala, "
                            "serta ID transaksi atau akun terkait agar L1 Command Center & Service Desk dapat "
                            "mencatat di Remedy dan PIC segera menelusuri lewat AOD."
                        ),
                    },
                    {
                        "question": "Bagaimana mekanisme eskalasi jika kendala belum selesai di L1?",
                        "answer": (
                            "Tiket diteruskan ke L2 Layer (IT Application Services, IFM, dan CISO) untuk "
                            "diagnostik alur proses, message, atau file, serta paralel ke Source Control & "
                            "Testing (Non-Prod) maupun L3 Development bila memerlukan perbaikan kode."
                        ),
                    },
                    {
                        "question": "Kapan dokumen RCA (Root Cause Analysis) wajib dibuat?",
                        "answer": (
                            "Sesuai tata kelola penanganan insiden Divisi IT APS, seluruh insiden dengan "
                            "kategori Severity 1 dan Severity 2 wajib dilengkapi dokumen RCA resmi setelah "
                            "layanan pulih."
                        ),
                    },
                    {
                        "question": "Apakah dukungan tersedia di luar jam operasional kantor?",
                        "answer": (
                            "Ya. Untuk insiden kritis (Severity 1) yang mengganggu kelangsungan transaksi, "
                            "monitoring dan tim siaga Dept. IT DCP mendukung respon 24×7 bersama L1 Command "
                            "Center serta Main & Backup PIC aplikasi."
                        ),
                    },
                ],
                "cta": {
                    "eyebrow": "Alur Pelaporan & Kontak PIC",
                    "title": "Butuh Panduan Alur Layanan atau Kontak PIC Aplikasi Terkait?",
                    "description": (
                        "Pelajari panduan 3 langkah penyampaian laporan & permintaan layanan atau buka "
                        "direktori resmi PIC Departemen IT DCP."
                    ),
                    "primary_label": "Buka Halaman Bantuan",
                    "primary_href": "/bantuan",
                    "secondary_label": "Direktori Tim & PIC",
                    "secondary_href": "/tentang/tim-dan-pic",
                },
            },
            "tata-kelola-handover": {
                "slug": "tata-kelola-handover",
                "template": "public/layanan/tata_kelola_handover.html",
                "nav_label": "Tata Kelola & Handover",
                "badge_icon": "fact_check",
                "badge": "Pilar 05 · Layanan Kami",
                "headline": "Standar Kualitas dari Awal hingga Evaluasi",
                "lead": (
                    "Departemen IT Delivery Channel, Payment & Integration System (DCP) memastikan setiap "
                    "aplikasi baru maupun perubahan besar lolos verifikasi kesiapan operasional (Handover OTI) "
                    "jalur APP & SVM, kelengkapan AOD/PP, serta tindak lanjut perbaikan berkelanjutan (OFI)."
                ),
                "primary_cta": {"label": "Cek Checklist OTI", "href": "#checklist-oti"},
                "secondary_cta": {"label": "Alur Perbaikan OFI", "href": "#siklus-ofi"},
                "preview_cards": [
                    {
                        "icon": "apps",
                        "title": "Jalur Aplikasi (APP)",
                        "description": (
                            "Validasi dokumen AOD & PP, hasil test planning Non-Prod, persetujuan RCB, "
                            "serta kesiapan Main & Backup PIC sebelum go-live."
                        ),
                        "footer": "4 Kriteria Kesiapan APP",
                        "dark": False,
                    },
                    {
                        "icon": "storage",
                        "title": "Jalur Infrastruktur (SVM)",
                        "description": (
                            "Verifikasi kapasitas server/VM, monitoring & alerting 24×7, backup & uji "
                            "restore Multi DC, serta kepatuhan keamanan operasional."
                        ),
                        "footer": "4 Kriteria Kesiapan SVM",
                        "dark": True,
                    },
                ],
                "checklist_eyebrow": "Kesiapan Operasional (OTI)",
                "checklist_title": "Checklist Handover Terstandar Dept. IT DCP",
                "checklist_image": "/static/images/aplikasi/app_xpora.webp",
                "checklist_image_alt": "Verifikasi kesiapan operasional aplikasi Dept. IT DCP",
                "tracks": [
                    {
                        "id": "app",
                        "tab_label": "Jalur APP (Aplikasi)",
                        "items": [
                            {
                                "icon": "description",
                                "title": "Dokumentasi AOD, PP & SOP Layanan",
                                "description": (
                                    "Dokumen Application Operations Design (Process Flow, Message Exchange, File "
                                    "Exchange), dokumen PP, serta panduan awal tersedia lengkap."
                                ),
                                "status": "Sudah",
                            },
                            {
                                "icon": "badge",
                                "title": "Penunjukan Main & Backup PIC",
                                "description": (
                                    "Penanggung jawab utama & cadangan di Dept. IT DCP telah ditetapkan serta "
                                    "terdaftar pada direktori layanan."
                                ),
                                "status": "Sudah",
                            },
                            {
                                "icon": "rule",
                                "title": "Validasi UAT, Non-Prod & RCB Process",
                                "description": (
                                    "Pengujian Non-Prod, verifikasi konfigurasi antar-env, persetujuan Release Control "
                                    "Board (RCB), serta prosedur rollback telah ditandatangani."
                                ),
                                "status": "Sudah",
                            },
                            {
                                "icon": "support_agent",
                                "title": "Matriks Eskalasi L1–L3 & SLA Vendor",
                                "description": (
                                    "Jalur eskalasi L1 (Remedy/Command Center), L2 (IT APS/IFM/CISO), L3 Development, "
                                    "dan SLA vendor pendukung telah terverifikasi."
                                ),
                                "status": "Sudah",
                            },
                        ],
                    },
                    {
                        "id": "svm",
                        "tab_label": "Jalur SVM (Server & VM)",
                        "items": [
                            {
                                "icon": "dns",
                                "title": "Kesiapan Server, VM & Optimasi Kapasitas",
                                "description": (
                                    "Spesifikasi CPU, memori, dan storage selaras proyeksi transaksi serta strategi "
                                    "optimasi sumber daya Divisi IT APS."
                                ),
                                "status": "Sudah",
                            },
                            {
                                "icon": "monitoring",
                                "title": "Integrasi Monitoring & Alerting 24×7",
                                "description": (
                                    "Pemantauan real-time server, aplikasi, jaringan, dan database aktif terhubung "
                                    "ke tim siaga 3S Dept. IT DCP."
                                ),
                                "status": "Sudah",
                            },
                            {
                                "icon": "backup",
                                "title": "Konfigurasi Backup & Strategi Multi DC / DRC",
                                "description": (
                                    "Jadwal backup harian/mingguan, uji restore berkala, dan sinkronisasi business "
                                    "continuity Multi DC telah teruji."
                                ),
                                "status": "Sudah",
                            },
                            {
                                "icon": "security",
                                "title": "Security Operations & Kepatuhan Akses",
                                "description": (
                                    "Security patching, hardening sistem operasi, pemantauan threat, dan kontrol hak "
                                    "akses operasional memenuhi tata kelola."
                                ),
                                "status": "Sudah",
                            },
                        ],
                    },
                ],
                "ofi": {
                    "image": "/static/images/tentang/profil_divisi_team.webp",
                    "image_alt": "Evaluasi dan perbaikan berkelanjutan OFI tim Dept. IT DCP",
                    "eyebrow": "Perbaikan Berkelanjutan (OFI)",
                    "title": "Mengubah Temuan Operasional Menjadi Peningkatan Nyata",
                    "paragraphs": [
                        (
                            "Tata kelola tidak berhenti setelah serah terima aplikasi selesai. Melalui catatan "
                            "Opportunity For Improvement (OFI), Dept. IT DCP menindaklanjuti celah proses, hasil "
                            "Root Cause Analysis (RCA Severity 1 & 2), Post-Implementation Review (PIR), serta "
                            "Incident Table Top Exercise reguler."
                        ),
                        (
                            "Setiap inisiatif perbaikan memiliki tujuan terukur, PIC penanggung jawab, serta "
                            "status penyelesaian yang dipantau berkala—termasuk pengembangan sistem monitoring "
                            "dan otomasi agar keandalan 99,9% terus terjaga."
                        ),
                    ],
                    "cards": [
                        {
                            "icon": "find_in_page",
                            "title": "Identifikasi Gap, RCA & PIR",
                            "description": (
                                "Menghimpun temuan dari evaluasi rilis, laporan RCA insiden, review audit, serta "
                                "hasil Table Top Exercise beserta target perbaikannya."
                            ),
                        },
                        {
                            "icon": "build_circle",
                            "title": "Eksekusi Inisiatif & Otomasi",
                            "description": (
                                "Menjalankan perbaikan prosedur operasional, Testing Automation, otomasi "
                                "pemantauan, serta pembaruan dokumen AOD/PP lintas tim."
                            ),
                        },
                        {
                            "icon": "task_alt",
                            "title": "Verifikasi & Standarisasi DCP",
                            "description": (
                                "Memastikan perbaikan terbukti efektif menekan defect rate maupun insiden berulang "
                                "sebelum ditetapkan menjadi standar layanan baru."
                            ),
                        },
                    ],
                },
                "faq_eyebrow": "Pertanyaan Umum",
                "faq_title": "FAQ Tata Kelola & Handover",
                "faq_lead": (
                    "Informasi ringkas mengenai checklist serah terima OTI jalur APP/SVM serta pengelolaan "
                    "inisiatif OFI di Dept. IT DCP."
                ),
                "faqs": [
                    {
                        "question": "Kapan proses Handover OTI wajib dilakukan?",
                        "answer": (
                            "Handover OTI wajib diselesaikan sebelum aplikasi baru atau pembaruan arsitektur besar "
                            "resmi beroperasi di Production dan diserahkan pengawalannya kepada tim operasional "
                            "Dept. IT DCP."
                        ),
                    },
                    {
                        "question": "Apa perbedaan jalur APP dan SVM pada checklist OTI?",
                        "answer": (
                            "Jalur APP memeriksa kelengkapan dokumentasi AOD/PP, persetujuan RCB/UAT, dan PIC "
                            "aplikasi; sedangkan jalur SVM memverifikasi kesiapan server, VM, monitoring & "
                            "alerting, backup/restore Multi DC, serta kepatuhan security."
                        ),
                    },
                    {
                        "question": "Bagaimana keterkaitan antara RCA insiden, PIR, dan inisiatif OFI?",
                        "answer": (
                            "Seluruh temuan evaluasi dari Post-Implementation Review (PIR) maupun Root Cause "
                            "Analysis (RCA) insiden Severity 1–2 dicatat menjadi inisiatif OFI dengan PIC jelas "
                            "agar perbaikan bersifat permanen dan terstandar."
                        ),
                    },
                ],
                "cta": {
                    "eyebrow": "Tata Kelola & Layanan Terpadu",
                    "title": "Ingin Melihat Siklus ITIL Lengkap atau Alur Pelaporan Eskalasi?",
                    "description": (
                        "Tinjau 8 pilar IT Basic Operation di halaman Peran & Tata Kelola atau pelajari panduan "
                        "3 langkah eskalasi layanan."
                    ),
                    "primary_label": "Peran & Tata Kelola ITIL",
                    "primary_href": "/tentang/peran-dan-tata-kelola",
                    "secondary_label": "Bantuan & FAQ",
                    "secondary_href": "/bantuan",
                },
            },
        },
        "app_details": {
            "bnidirect-cash": {
                "badge_icon": "account_balance",
                "badge_label": "Wholesale Banking",
                "hero_subtitle": (
                    "Platform perbankan digital korporasi terpadu untuk pengelolaan kas, pembayaran massal, "
                    "likuiditas, serta otorisasi transaksi bertingkat secara aman dan real-time."
                ),
                "overview_eyebrow": "Gambaran Umum Aplikasi",
                "overview_title": "Pengelolaan Kas Korporasi Skala Besar",
                "overview_paragraphs": [
                    (
                        "BNIdirect Cash dirancang untuk perusahaan dan institusi yang membutuhkan kendali "
                        "penuh atas arus kas operasional. Mulai dari pembayaran gaji atau pemasok dalam "
                        "jumlah besar hingga rekonsiliasi tagihan Virtual Account, seluruh aktivitas "
                        "dilakukan dalam satu portal terintegrasi."
                    ),
                    (
                        "Keandalan transaksi pada platform ini menjadi prioritas utama Dept. IT DCP "
                        "(Divisi IT APS), terutama pada periode puncak seperti tanggal gajian, tenggat "
                        "pembayaran pajak, dan tutup buku akhir bulan."
                    ),
                ],
                "features_eyebrow": "Kapabilitas Utama",
                "features_title": "Empat Fitur Inti BNIdirect Cash",
                "features": [
                    {
                        "icon": "payments",
                        "title": "Mass Payment & Transfer",
                        "description": (
                            "Eksekusi ribuan transaksi transfer sekaligus (payroll, vendor, maupun "
                            "SKN/RTGS/BI-FAST) secara terjadwal atau instan."
                        ),
                    },
                    {
                        "icon": "water_drop",
                        "title": "Liquidity & Bill Management",
                        "description": (
                            "Pengaturan cash pooling, sweeping otomatis antar-rekening anak perusahaan, serta "
                            "pemantauan tagihan rutin terpusat."
                        ),
                    },
                    {
                        "icon": "receipt_long",
                        "title": "Tax Payment MPN G3 & VA Billing",
                        "description": (
                            "Pembayaran penerimaan negara (MPN G3) serta pengelolaan tagihan dan rekonsiliasi "
                            "Virtual Account secara akurat."
                        ),
                    },
                    {
                        "icon": "verified_user",
                        "title": "Otorisasi Bertingkat Maker-Approver-Releaser",
                        "description": (
                            "Kontrol berlapis dengan pemisahan peran Maker, Approver, dan Releaser untuk "
                            "menjaga tata kelola dan keamanan transaksi."
                        ),
                    },
                ],
                "role_title": "Peran Tim Dept. IT DCP pada BNIdirect Cash",
                "role_description": (
                    "Tim Departemen IT DCP mengawal stabilitas BNIdirect Cash melalui validasi RCB & "
                    "pengujian Non-Prod sebelum rilis fitur baru, monitoring & alerting 24×7 terhadap jalur "
                    "pembayaran inti, optimasi kapasitas menjelang akhir bulan, serta eskalasi L1–L3 sesuai SLA."
                ),
                "role_highlights": [
                    {"title": "Rilis & RCB", "detail": "Validasi CR/MR di luar jam sibuk"},
                    {"title": "Monitoring 24×7", "detail": "Target High Up Time 99,9%"},
                    {"title": "Eskalasi & SLA", "detail": "Penanganan L1–L3 & diagnostik AOD"},
                ],
            },
            "bnidirect-bisnis": {
                "badge_icon": "storefront",
                "badge_label": "Perbankan Bisnis UMKM",
                "hero_subtitle": (
                    "Platform praktis manajemen keuangan bisnis UMKM dengan otorisasi tunggal yang cepat, "
                    "rekap finansial instan, transfer B2B, serta akses pembiayaan usaha."
                ),
                "overview_eyebrow": "Gambaran Umum Aplikasi",
                "overview_title": "Kemudahan Operasional Finansial Pelaku UMKM",
                "overview_paragraphs": [
                    (
                        "BNIdirect Bisnis menghadirkan pengalaman perbankan digital yang ringkas dan efisien "
                        "bagi pelaku usaha kecil hingga menengah untuk mengelola pemasukan, transfer ke "
                        "pemasok, serta pemantauan arus kas harian tanpa proses berlapis yang rumit."
                    ),
                    (
                        "Dept. IT DCP memastikan layanan tetap responsif dan tersedia sepanjang jam "
                        "operasional bisnis melalui monitoring aktif, Preventive Maintenance berkala, serta "
                        "dukungan PIC aplikasi yang sigap."
                    ),
                ],
                "features_eyebrow": "Kapabilitas Utama",
                "features_title": "Empat Fitur Inti BNIdirect Bisnis",
                "features": [
                    {
                        "icon": "touch_app",
                        "title": "Single Otorisasi Praktis",
                        "description": (
                            "Alur persetujuan transaksi yang cepat untuk pemilik usaha agar pembayaran "
                            "operasional dapat segera dieksekusi."
                        ),
                    },
                    {
                        "icon": "summarize",
                        "title": "Rekap Finansial Instan",
                        "description": (
                            "Ringkasan mutasi rekening, arus kas masuk-keluar, dan laporan transaksi siap "
                            "diunduh kapan saja untuk pembukuan."
                        ),
                    },
                    {
                        "icon": "bolt",
                        "title": "Instant Transfer & B2B Pertamina",
                        "description": (
                            "Dukungan transfer real-time antarbank serta pembayaran mitra B2B strategis seperti "
                            "penebusan SPBU Pertamina secara terintegrasi."
                        ),
                    },
                    {
                        "icon": "account_balance_wallet",
                        "title": "Akses SME Financing",
                        "description": (
                            "Kemudahan pengajuan fasilitas pembiayaan usaha bagi nasabah UMKM secara digital "
                            "dan terhubung dengan layanan BNI."
                        ),
                    },
                ],
                "role_title": "Peran Tim Dept. IT DCP pada BNIdirect Bisnis",
                "role_description": (
                    "Tim Dept. IT DCP menjaga kelancaran kanal transaksi UMKM melalui pengujian rilis Non-Prod "
                    "yang ketat, pemantauan antrean transfer instan & B2B secara real-time, backup/restore "
                    "rutin, serta penanganan kendala pengguna terukur."
                ),
                "role_highlights": [
                    {"title": "Uji & Rilis Terjaga", "detail": "Testing Non-Prod & RCB Process"},
                    {"title": "Stabilitas Kanal B2B", "detail": "Pemantauan transaksi & alert aktif"},
                    {"title": "Respon PIC Cepat", "detail": "Dukungan User Support & SLA"},
                ],
            },
            "bnidirect-ecosystem": {
                "badge_icon": "hub",
                "badge_label": "Supply Chain, Receivables, Trade & FX",
                "hero_subtitle": (
                    "Rangkaian modul spesialis korporasi yang menghubungkan rantai pasok (MT940), penagihan "
                    "Virtual Account, pembiayaan perdagangan internasional (LC/SKBDN), dan transaksi valas."
                ),
                "overview_eyebrow": "Gambaran Umum Ekosistem",
                "overview_title": "Solusi Terintegrasi Rantai Pasok & Perdagangan Global",
                "overview_paragraphs": [
                    (
                        "Ekosistem BNIdirect melengkapi kebutuhan spesifik nasabah korporasi yang memerlukan "
                        "integrasi host-to-host, pelacakan piutang otomatis, instrumen trade finance, hingga "
                        "konversi mata uang asing real-time."
                    ),
                    (
                        "Mengacu pada dokumen Application Operations Design (AOD), Dept. IT DCP mengawasi "
                        "Process Flow, Message Exchange Flow, dan File Exchange Flow lintas modul agar setiap "
                        "pertukaran data berjalan akurat dan tepat waktu."
                    ),
                ],
                "tabs_eyebrow": "Eksplorasi Modul Ekosistem",
                "tabs_title": "Empat Modul Spesialis Ekosistem BNIdirect",
                "tabs": [
                    {
                        "id": 0,
                        "label": "Supply Chain",
                        "icon": "conveyor_belt",
                        "title": "Supply Chain Financing & MT940 Reporting",
                        "description": (
                            "Mengelola pembiayaan rantai pasok dari prinsipal hingga distributor serta "
                            "pengiriman laporan rekening standar SWIFT MT940 secara otomatis."
                        ),
                        "points": [
                            "Pertukaran file rekonsiliasi MT940 terjadwal untuk ERP korporasi.",
                            "Pemantauan pencairan dan pelunasan pembiayaan rantai pasok.",
                            "Validasi File & Message Exchange Flow bersama tim integrasi DCP.",
                        ],
                    },
                    {
                        "id": 1,
                        "label": "Receivables",
                        "icon": "receipt",
                        "title": "Receivables Management & Virtual Account",
                        "description": (
                            "Optimalisasi penerimaan tagihan melalui skema Virtual Account Open Loop maupun "
                            "Billing dengan identifikasi pembayar otomatis."
                        ),
                        "points": [
                            "Notifikasi pembayaran real-time menuju sistem penagihan mitra bisnis.",
                            "Mendukung skema VA Open Loop, Closed Payment, hingga rekonsiliasi massal.",
                            "Monitoring keandalan callback integrasi & antrean transaksi 24×7.",
                        ],
                    },
                    {
                        "id": 2,
                        "label": "Trade",
                        "icon": "local_shipping",
                        "title": "Trade Finance (LC, SKBDN & e-Garansi Bank)",
                        "description": (
                            "Layanan digital untuk pembukaan, perubahan, dan pemantauan Letter of Credit (LC), "
                            "SKBDN, serta jaminan perdagangan secara terdokumentasi."
                        ),
                        "points": [
                            "Pengajuan penerbitan dan amandemen instrumen LC/SKBDN berbasis web.",
                            "Integrasi pelacakan status dokumen perdagangan domestik & ekspor-impor.",
                            "Pengawasan perubahan jadwal rilis serta kesiapan Multi DC.",
                        ],
                    },
                    {
                        "id": 3,
                        "label": "FX",
                        "icon": "currency_exchange",
                        "title": "Foreign Exchange (FX) Real-Time",
                        "description": (
                            "Eksekusi transaksi jual-beli valuta asing berbasis kurs kompetitif langsung di "
                            "portal dengan penyelesaian yang cepat dan transparan."
                        ),
                        "points": [
                            "Pemantauan kurs valas langsung sesuai jendela pasar berjalan.",
                            "Integrasi pembukuan transaksi valas ke rekening korporasi.",
                            "Pengawasan latensi integrasi pesan dan ketahanan sistem di jam puncak.",
                        ],
                    },
                ],
                "role_title": "Peran Tim Dept. IT DCP pada Ekosistem BNIdirect",
                "role_description": (
                    "Dept. IT DCP menjaga kesinambungan pertukaran pesan & file (MT940, callback VA, trade "
                    "messaging, dan kurs FX) dengan mengacu dokumentasi AOD, monitoring integrasi real-time, "
                    "serta kesiapan backup & business continuity."
                ),
                "role_highlights": [
                    {"title": "Diagnostik AOD", "detail": "Process, Message & File Flow"},
                    {"title": "Keandalan Integrasi", "detail": "Operasi 24×7 & Multi DC"},
                    {"title": "Tata Kelola Rilis", "detail": "RCB & Testing Non-Prod"},
                ],
            },
            "xpora": {
                "badge_icon": "public",
                "badge_label": "Ekosistem Ekspor UMKM",
                "hero_subtitle": (
                    "Ekosistem digital BNI untuk membantu pelaku UMKM naik kelas melalui pendekatan Go "
                    "Productive, Go Digital, dan Go Global menuju pasar ekspor."
                ),
                "overview_eyebrow": "Gambaran Umum Aplikasi",
                "overview_title": "Mendampingi UMKM Menembus Pasar Ekspor Global",
                "overview_paragraphs": [
                    (
                        "BNI Xpora menjembatani pelaku UMKM Indonesia dengan kesiapan produksi, literasi "
                        "digital, kurasi produk, hingga mempertemukan dengan pembeli internasional melalui "
                        "layanan business matching."
                    ),
                    (
                        "Tim Dept. IT DCP mengawal pembaruan aplikasi dan pemeliharaan basis data terencana "
                        "(di luar jam sibuk WIB) agar portal edukasi maupun matchmaking selalu optimal "
                        "diakses UMKM di seluruh Indonesia."
                    ),
                ],
                "features_eyebrow": "Kapabilitas Utama",
                "features_title": "Tiga Pilar Fitur BNI Xpora",
                "features": [
                    {
                        "icon": "trending_up",
                        "title": "Cek Level Bisnis & Inspirasi",
                        "description": (
                            "Asesmen kesiapan usaha UMKM (Go Productive, Go Digital, Go Global) lengkap dengan "
                            "artikel kurasi dan materi pembelajaran bisnis."
                        ),
                    },
                    {
                        "icon": "handshake",
                        "title": "Business Matching Ekspor",
                        "description": (
                            "Menghubungkan produk unggulan UMKM terkurasi dengan mitra pembeli dan peluang "
                            "pameran dagang di berbagai negara."
                        ),
                    },
                    {
                        "icon": "paid",
                        "title": "Solusi Pendanaan UMKM",
                        "description": (
                            "Informasi serta pintu akses fasilitas pembiayaan modal kerja maupun ekspor untuk "
                            "mendorong ekspansi kapasitas produksi."
                        ),
                    },
                    {
                        "icon": "language",
                        "title": "Etalase Produk & Komunitas",
                        "description": (
                            "Direktori profil usaha dan produk siap ekspor untuk memperkuat visibilitas UMKM "
                            "di ekosistem mitra."
                        ),
                    },
                ],
                "role_title": "Peran Tim Dept. IT DCP pada BNI Xpora",
                "role_description": (
                    "Dept. IT DCP mengawal program Maximize Uptime BNI Xpora mencakup pemeliharaan database "
                    "pada dini hari WIB, security patching berkala, pemantauan performa portal, serta "
                    "koordinasi cepat bersama vendor pendukung."
                ),
                "role_highlights": [
                    {"title": "Maximize Uptime", "detail": "Maintenance terencana dini hari WIB"},
                    {"title": "Security Operations", "detail": "Patching rutin & threat monitoring"},
                    {"title": "Sinergi Vendor", "detail": "Koordinasi L1–L3 & SLA jelas"},
                ],
            },
            "gb-online": {
                "badge_icon": "verified",
                "badge_label": "Trade & Bank Garansi Digital",
                "hero_subtitle": (
                    "Layanan digital penerbitan, verifikasi keaslian warkat/sertifikat, serta pelacakan "
                    "status Garansi Bank secara cepat, akurat, dan terdokumentasi."
                ),
                "overview_eyebrow": "Gambaran Umum Aplikasi",
                "overview_title": "Transparansi & Keaslian Garansi Bank Digital",
                "overview_paragraphs": [
                    (
                        "GB Online menyederhanakan siklus Garansi Bank bagi nasabah korporasi, pemilik proyek, "
                        "dan unit internal—mulai dari pengajuan penerbitan warkat hingga pengecekan keaslian "
                        "sertifikat secara daring oleh pihak penerima jaminan."
                    ),
                    (
                        "Dept. IT DCP menjaga stabilitas sistem penerbitan, keutuhan arsip backup/restore, "
                        "serta pembaharuan komponen teknologi sesuai peta jalan Maximize Uptime."
                    ),
                ],
                "features_eyebrow": "Kapabilitas Utama",
                "features_title": "Empat Fitur Inti GB Online",
                "features": [
                    {
                        "icon": "description",
                        "title": "Penerbitan Garansi Bank Digital",
                        "description": (
                            "Pemrosesan pengajuan hingga penerbitan warkat Garansi Bank secara digital "
                            "mengurangi ketergantungan dokumen fisik."
                        ),
                    },
                    {
                        "icon": "qr_code_scanner",
                        "title": "Verifikasi Keabsahan Warkat",
                        "description": (
                            "Pihak penerima jaminan dapat memastikan keaslian sertifikat Garansi Bank secara "
                            "instan dan tepercaya."
                        ),
                    },
                    {
                        "icon": "track_changes",
                        "title": "Pemantauan Status Pengajuan",
                        "description": (
                            "Pelacakan progres penerbitan, masa berlaku, hingga jatuh tempo garansi secara "
                            "real-time di satu tampilan."
                        ),
                    },
                    {
                        "icon": "folder_shared",
                        "title": "Pelaporan & Riwayat Terdokumentasi",
                        "description": (
                            "Rekam jejak sertifikat aktif dan arsip transaksi tersimpan rapi mendukung audit "
                            "maupun kebutuhan proyek."
                        ),
                    },
                ],
                "role_title": "Peran Tim Dept. IT DCP pada GB Online",
                "role_description": (
                    "Tim Dept. IT DCP menjaga GB Online tetap aman dan tersedia melalui monitoring proaktif, "
                    "pengawalan perubahan fitur via RCB & Berita Acara Deployment, backup/restore berkala, "
                    "serta penunjukan PIC inhouse."
                ),
                "role_highlights": [
                    {"title": "Keamanan Warkat", "detail": "Security patching & kontrol akses"},
                    {"title": "Backup & Multi DC", "detail": "Kesiapan DRC & uji restore"},
                    {"title": "Tata Kelola Rilis", "detail": "Validasi Non-Prod & PIR"},
                ],
            },
            "cxo-dan-dashboard": {
                "badge_icon": "analytics",
                "badge_label": "Operasional & Pelaporan Kanal",
                "hero_subtitle": (
                    "Platform operasional dan visibilitas pelaporan kanal layanan terpadu yang mencakup CXO, "
                    "Dashboard BG, Dashboard BPJS, serta pemantauan kanal EDC."
                ),
                "overview_eyebrow": "Gambaran Umum Layanan",
                "overview_title": "Visibilitas Operasional & Rekonsiliasi Kanal Layanan",
                "overview_paragraphs": [
                    (
                        "Kelompok platform CXO & Dashboard menyajikan data pelaporan, pemantauan transaksi "
                        "harian, dan alat bantu rekonsiliasi bagi tim operasional maupun pemangku kepentingan "
                        "bisnis di empat layanan utama: CXO, Dashboard BG, Dashboard BPJS, dan EDC."
                    ),
                    (
                        "Dept. IT DCP memantau ketersediaan pelaporan harian, menjaga kesehatan database dan "
                        "peremajaan OS/framework, serta memastikan dukungan cepat apabila terjadi kendala "
                        "penarikan data."
                    ),
                ],
                "features_eyebrow": "Cakupan Layanan",
                "features_title": "Empat Modul Utama CXO & Dashboard",
                "features": [
                    {
                        "icon": "dashboard",
                        "title": "Portal Operasional CXO",
                        "description": (
                            "Pusat pemantauan dan pelaporan kinerja layanan digital pendukung kebutuhan "
                            "operasional serta manajemen."
                        ),
                    },
                    {
                        "icon": "assessment",
                        "title": "Dashboard Bank Garansi (BG)",
                        "description": (
                            "Ringkasan analitik dan pemantauan portofolio transaksi Garansi Bank untuk "
                            "visibilitas bisnis."
                        ),
                    },
                    {
                        "icon": "health_and_safety",
                        "title": "Dashboard Layanan BPJS",
                        "description": (
                            "Pemantauan arus transaksi, status integrasi, dan rekonsiliasi pembayaran BPJS "
                            "secara terstruktur."
                        ),
                    },
                    {
                        "icon": "point_of_sale",
                        "title": "Pemantauan Kanal EDC",
                        "description": (
                            "Pelacakan kinerja transaksi terminal Electronic Data Capture (EDC) serta "
                            "indikator kesehatan operasional kanal."
                        ),
                    },
                ],
                "role_title": "Peran Tim Dept. IT DCP pada CXO & Dashboard",
                "role_description": (
                    "Tim Dept. IT DCP memastikan pipeline pelaporan CXO, Dashboard BG, Dashboard BPJS, "
                    "dan EDC tetap lancar melalui monitoring job harian, optimasi sumber daya & storage, "
                    "peremajaan OS/DB terencana, serta dokumentasi perubahan yang tertib."
                ),
                "role_highlights": [
                    {"title": "Pipeline Pelaporan", "detail": "Pemantauan harian CXO, BG, BPJS, EDC"},
                    {"title": "Lifecycle Aset IT", "detail": "Pembaruan OS, DB & framework"},
                    {"title": "Optimasi Kapasitas", "detail": "Evaluasi storage & performa query"},
                ],
            },
        },
        "kabar_articles": [],
        "maintenance_schedules": [],
        "help_center": {
            "eyebrow": "Pusat Bantuan · Dept. IT DCP · Divisi IT APS",
            "headline": "Bantuan, FAQ & Kontak Layanan",
            "lead": (
                "Temukan jawaban atas pertanyaan operasional yang paling sering diajukan, atau hubungi "
                "langsung tim Departemen IT Delivery Channel, Payment & Integration System (DCP) "
                "melalui nomor telepon dan email resmi di bawah ini."
            ),
            "contacts": {
                "phone_label": "Telepon & Hotline Operasional",
                "phone_display": 'Belum tersedia',
                "phone_href": '',
                "phone_note": '',
                "email_label": "Email Resmi Dept. IT DCP",
                "email_address": 'Belum tersedia',
                "email_href": '',
                "email_note": '',
                "hours_reguler": 'Belum tersedia',
                "hours_critical": 'Konfirmasi melalui pengelola',
                "ticket_note": "Pencatatan tiket terpusat melalui Remedy (L1 Service Desk → L2 Dept. IT DCP → L3 Development).",
            },
            "faq_categories": ["Semua", "Pelaporan & SLA", "Pemeliharaan & Rilis", "Kontak & PIC"],
            "faqs": [
                {
                    "category": "Pelaporan & SLA",
                    "question": "Bagaimana cara melaporkan kendala aplikasi atau mengajukan permintaan layanan?",
                    "answer": (
                        "Untuk kendala teknis mendesak atau gangguan transaksi, segera catat tiket melalui "
                        "Remedy (L1 Service Desk / Command Center) agar diproses sesuai prioritas Severity 1–3. "
                        "Untuk kebutuhan koordinasi lanjutan, Service Request (SR), atau pertanyaan non-insiden, "
                        "Hubungi pengelola melalui kanal dukungan resmi."
                    ),
                },
                {
                    "category": "Pelaporan & SLA",
                    "question": "Apa perbedaan antara Service Request (SR/MR) dan Incident?",
                    "answer": (
                        "Service Request (SR) atau Maintenance Request (MR) adalah permintaan layanan terencana—seperti "
                        "penambahan hak akses, penarikan data, atau penjadwalan perubahan fitur. Sementara Incident (IR) "
                        "digunakan saat layanan yang seharusnya normal tiba-tiba gagal berjalan, muncul error, atau "
                        "mengalami penurunan performa."
                    ),
                },
                {
                    "category": "Pelaporan & SLA",
                    "question": "Kapan jam operasional dukungan Dept. IT DCP tersedia?",
                    "answer": (
                        "Koordinasi layanan reguler (Service Request, persiapan rilis, dan handover OTI) dilayani "
                        "pada hari kerja Senin–Jumat pukul 08:00–17:00 WIB. Khusus insiden kritis atau gangguan "
                        "transaksi produksi, tim siaga 3S (Selalu Siap Siaga) Dept. IT DCP siap mengawal 24×7."
                    ),
                },
                {
                    "category": "Pemeliharaan & Rilis",
                    "question": "Apa bedanya Pemeliharaan Terjadwal dengan gangguan sistem?",
                    "answer": (
                        "Pemeliharaan Terjadwal adalah kegiatan peningkatan kapasitas, patching keamanan, atau rilis "
                        "yang sudah disetujui Release Control Board (RCB) dan umumnya dilakukan dini hari (WIB) agar "
                        "tidak mengganggu jam kerja bisnis. Daftar lengkap jendela waktu WIB dan dampaknya dapat dilihat "
                        "di halaman Jadwal Pemeliharaan."
                    ),
                },
                {
                    "category": "Pemeliharaan & Rilis",
                    "question": "Bagaimana cara memantau rilis fitur terbaru dan jadwal pemeliharaan?",
                    "answer": (
                        "Seluruh pengumuman rilis fitur baru dan informasi pemeliharaan terencana dipublikasikan di menu "
                        "Kabar & Edukasi (/kabar) serta halaman Jadwal Pemeliharaan (/jadwal-pemeliharaan) lengkap "
                        "dengan catatan dampak bagi pengguna bisnis."
                    ),
                },
                {
                    "category": "Kontak & PIC",
                    "question": "Siapa PIC yang dapat dihubungi untuk BNIdirect, BNI Xpora, GB Online, atau CXO?",
                    "answer": (
                        "Setiap aplikasi memiliki penanggung jawab resmi yang dapat dilihat pada halaman Tim & Direktori PIC "
                        "(/tentang/tim-dan-pic) maupun di masing-masing halaman detail aplikasi—lengkap dengan model dukungan "
                        "Inhouse, Vendor, atau Inhouse & Vendor."
                    ),
                },
                {
                    "category": "Kontak & PIC",
                    "question": "Informasi apa yang sebaiknya disiapkan sebelum menghubungi telepon atau email dukungan?",
                    "answer": (
                        "Sertakan nama aplikasi, waktu kejadian (WIB), nomor tiket Remedy (jika sudah dibuat), ringkasan "
                        "kronologi kendala, serta tangkapan layar pesan error atau referensi transaksi agar investigasi "
                        "awal tim dapat langsung fokus mencari akar masalah."
                    ),
                },
            ],
        },
    }


async def _call_gas(method: str, action: str, payload: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
    """Send authenticated POST JSON (`text/plain;charset=utf-8`) request to Google Apps Script (/exec)."""
    settings = get_settings()
    if not settings.has_gas:
        return None

    body: dict[str, Any] = {"api_key": settings.GAS_API_KEY, "action": action}
    if payload:
        body.update(payload)

    # Apps Script Web App (`doPost`) reads `text/plain;charset=utf-8` reliably across redirects.
    timeout = httpx.Timeout(390.0, connect=15.0) if action == "syncExcel" else 25.0
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        resp = await client.post(
            settings.GAS_URL,
            content=json.dumps(body, ensure_ascii=False),
            headers={"Content-Type": "text/plain;charset=utf-8"},
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict):
            return data
    return None


def _normalize_public_article(article: dict[str, Any]) -> dict[str, Any]:
    raw_category = str(article.get("category") or "").strip()
    category = {
        "berita": "Info Rilis & Pembaruan", "rilis": "Info Rilis & Pembaruan",
        "kabar": "Info Rilis & Pembaruan", "edukasi": "Tips & Edukasi",
    }.get(raw_category.lower(), raw_category)
    slug = str(article.get("slug") or "")
    return {
        **article,
        "category": category,
        "badge": article.get("badge") or category,
        "href": article.get("href") or f"/kabar/{slug}",
        "cta_label": article.get("cta_label") or "Baca selengkapnya",
        "paragraphs": article.get("paragraphs") or [line for line in str(article.get("body") or article.get("summary") or "").splitlines() if line.strip()],
        "image": article.get("image") or "/static/images/kabar/news_release.webp",
        "image_alt": article.get("image_alt") or str(article.get("title") or ""),
    }


def _normalize_public_maintenance(item: dict[str, Any]) -> dict[str, Any]:
    return {
        **item,
        "full_date": item.get("full_date") or item.get("date") or "-",
        "day": item.get("day") or "-",
        "month_year": item.get("month_year") or "",
        "time_window": item.get("time_window") or "-",
        "impact_note": item.get("impact_note") or item.get("summary") or "",
        "app_name": item.get("app_name") or "-",
        "pic": item.get("pic") or "-",
    }


async def get_public_portal(force_refresh: bool = False) -> dict[str, Any]:
    """Fetch live public content and retain static editorial information."""
    cache_key = "public:portal"
    if not force_refresh:
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    settings = get_settings()
    data = _default_public_portal_data()

    if settings.has_gas:
        try:
            remote = await _call_gas("POST", "getPublicPortal")
            if remote and remote.get("ok"):
                # Merge live public fields over structural defaults so UI never breaks
                for key in (
                    "applications",
                    "app_details",
                    "news_tabs",
                    "kabar_articles",
                    "maintenance_schedules",
                    "commitment_highlights",
                    "help_center",
                    "hero_slides",
                    "division_profile",
                    "service_governance",
                    "service_pillars",
                    "last_updated",
                ):
                    if key in remote and remote[key] is not None:
                        data[key] = remote[key]
        except Exception:
            # Static information remains available when GAS cannot be reached.
            pass

    data["applications"] = [_enrich_app_entry(a) for a in data.get("applications", []) if isinstance(a, dict)]
    # The GAS content sheet supplies articles and scheduled maintenance.
    # Build homepage news from the same confirmed content.
    data["kabar_articles"] = [_normalize_public_article(a) for a in data.get("kabar_articles", []) if isinstance(a, dict)]
    data["maintenance_schedules"] = [_normalize_public_maintenance(a) for a in data.get("maintenance_schedules", []) if isinstance(a, dict)]
    for tab in data.get("news_tabs", []):
        category = {"Info Rilis": "Info Rilis & Pembaruan", "Jadwal Pemeliharaan": "Jadwal Pemeliharaan", "Tips & Edukasi": "Tips & Edukasi"}.get(tab.get("label"))
        if category == "Jadwal Pemeliharaan":
            tab["items"] = [
                {
                    "title": item.get("title", ""),
                    "summary": item.get("impact_note", ""),
                    "date": item.get("full_date", "-"),
                    "image": "/static/images/kabar/news_maintenance.webp",
                    "image_alt": "Jadwal pemeliharaan",
                    "badge": item.get("status") or "Jadwal Pemeliharaan",
                    "href": "/jadwal-pemeliharaan",
                    "cta_label": "Lihat agenda",
                }
                for item in data["maintenance_schedules"][:3]
            ]
        else:
            tab["items"] = [a for a in data["kabar_articles"] if a.get("category") == category][:3]
    cache.set(cache_key, data, ttl_seconds=settings.CACHE_TTL_ACTIVE)
    return data


async def post_gas_action(
    action: str,
    payload: dict[str, Any],
    invalidate_prefixes: Optional[list[str]] = None,
    *,
    actor: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Execute write mutation on GAS with actor context and invalidate affected FastAPI caches."""
    body = dict(payload or {})
    if actor:
        body["actor"] = {
            "user_id": str(actor.get("user_id", "")),
            "username": str(actor.get("username", "")),
            "nama_lengkap": str(actor.get("nama_lengkap", "")),
            "role": str(actor.get("role", "Viewer")),
        }
    res = await _call_gas("POST", action, body)
    for prefix in invalidate_prefixes or []:
        cache.invalidate(prefix)
    return res or {"ok": False, "error": "GAS_URL belum dikonfigurasi"}


def search_portal_items(portal_data: dict[str, Any], query: str) -> list[dict[str, str]]:
    """Filter public apps, capabilities, quick links, and news for Ctrl+K quick search."""
    q = (query or "").strip().lower()
    results: list[dict[str, str]] = []

    app_details = portal_data.get("app_details") or {}
    for app in portal_data.get("applications", []):
        detail = app_details.get(app["slug"], {})
        feat_hay = " ".join(
            [detail.get("overview_title", ""), detail.get("role_description", "")]
            + [f"{f.get('title', '')} {f.get('description', '')}" for f in detail.get("features", [])]
            + [f"{t.get('label', '')} {t.get('title', '')} {' '.join(t.get('points', []))}" for t in detail.get("tabs", [])]
        )
        hay = f"{app['name']} {app['category']} {app.get('directory_category', '')} {app['summary']} {app['main_pic']} {app.get('backup_pic', '')} {feat_hay}".lower()
        if not q or q in hay:
            results.append(
                {
                    "type": "Aplikasi",
                    "title": app["name"],
                    "subtitle": f"{app['category']} · {app['status']}",
                    "href": app["href"],
                }
            )

    for cap in portal_data.get("capabilities", []):
        hay = f"{cap['tab_label']} {cap['title']} {cap['description']}".lower()
        if not q or q in hay:
            results.append(
                {
                    "type": "Layanan ITIL",
                    "title": cap["tab_label"],
                    "subtitle": cap["title"],
                    "href": cap["cta_href"],
                }
            )

    for ql in portal_data.get("quick_links", []):
        hay = f"{ql['title']} {ql['subtitle']}".lower()
        if not q or q in hay:
            results.append(
                {
                    "type": "Akses Cepat",
                    "title": ql["title"],
                    "subtitle": ql["subtitle"],
                    "href": ql["href"],
                }
            )

    profile = portal_data.get("division_profile") or {}
    if profile:
        profile_hay = " ".join(
            [
                profile.get("headline", ""),
                profile.get("lead", ""),
                profile.get("values_eyebrow", ""),
                profile.get("values_title", ""),
            ]
            + (profile.get("split") or {}).get("paragraphs", [])
            + [
                f"{v.get('title', '')} {v.get('description', '')} {' '.join(v.get('points', []))}"
                for v in profile.get("core_values", [])
            ]
        ).lower()
        if not q or q in profile_hay:
            results.append(
                {
                    "type": "Tentang Kami",
                    "title": "Profil Divisi IT APS & Dept. IT DCP",
                    "subtitle": profile.get("headline", ""),
                    "href": "/tentang/profil-divisi",
                }
            )

    governance = portal_data.get("service_governance") or {}
    if governance:
        gov_hay = " ".join(
            [governance.get("headline", ""), governance.get("lead", ""), governance.get("lifecycle_title", "")]
            + [f"{p.get('title', '')} {p.get('subtitle', '')} {p.get('description', '')}" for p in governance.get("phases", [])]
            + (governance.get("split") or {}).get("mandates", [])
            + [f"{op.get('title', '')} {' '.join(op.get('points', []))}" for op in governance.get("basic_operations", [])]
        ).lower()
        if not q or q in gov_hay:
            results.append(
                {
                    "type": "Tentang Kami",
                    "title": "Peran Dept. IT DCP & Tata Kelola (ITIL)",
                    "subtitle": governance.get("headline", ""),
                    "href": "/tentang/peran-dan-tata-kelola",
                }
            )

    for slug, pillar in (portal_data.get("service_pillars") or {}).items():
        pillar_hay = " ".join(
            [pillar.get("nav_label", ""), pillar.get("headline", ""), pillar.get("lead", "")]
            + [f"{h.get('title', '')} {h.get('subtitle', '')}" for h in pillar.get("hero_strips", [])]
            + (pillar.get("split") or {}).get("paragraphs", [])
            + (pillar.get("split") or {}).get("highlights", [])
            + [f"{s.get('title', '')} {s.get('description', '')}" for s in pillar.get("steps", [])]
            + [f"{st.get('title', '')} {st.get('description', '')}" for st in pillar.get("stages", [])]
            + [f"{pc.get('title', '')} {pc.get('description', '')} {pc.get('target', '')}" for pc in pillar.get("priority_cards", [])]
            + [f"{item.get('title', '')} {item.get('description', '')}" for tr in pillar.get("tracks", []) for item in tr.get("items", [])]
            + (pillar.get("ofi") or {}).get("paragraphs", [])
            + [f"{oc.get('title', '')} {oc.get('description', '')}" for oc in (pillar.get("ofi") or {}).get("cards", [])]
        ).lower()
        if not q or q in pillar_hay:
            results.append(
                {
                    "type": "Pilar Layanan",
                    "title": pillar.get("nav_label", slug),
                    "subtitle": pillar.get("headline", ""),
                    "href": f"/layanan/{slug}",
                }
            )

    seen_news: set[str] = set()
    for art in portal_data.get("kabar_articles", []):
        if art["slug"] in seen_news:
            continue
        hay = f"{art.get('title', '')} {art.get('category', '')} {art.get('badge', '')} {art.get('summary', '')}".lower()
        if not q or q in hay:
            seen_news.add(art["slug"])
            results.append(
                {
                    "type": art.get("badge", "Kabar"),
                    "title": art["title"],
                    "subtitle": art.get("date", ""),
                    "href": art["href"],
                }
            )

    for tab in portal_data.get("news_tabs", []):
        for item in tab.get("items", []):
            if item["slug"] in seen_news:
                continue
            hay = f"{item['title']} {item['badge']} {item['summary']}".lower()
            if not q or q in hay:
                seen_news.add(item["slug"])
                results.append(
                    {
                        "type": item["badge"],
                        "title": item["title"],
                        "subtitle": item["date"],
                        "href": item["href"],
                    }
                )

    for sched in portal_data.get("maintenance_schedules", []):
        hay = f"{sched.get('title', '')} {sched.get('app_name', '')} {sched.get('impact_note', '')}".lower()
        if not q or q in hay:
            results.append(
                {
                    "type": f"Pemeliharaan · {sched.get('status', '')}",
                    "title": f"{sched['app_name']} — {sched['title']}",
                    "subtitle": f"{sched.get('full_date', '')} ({sched.get('time_window', '')})",
                    "href": "/jadwal-pemeliharaan",
                }
            )

    help_center = portal_data.get("help_center") or {}
    if help_center:
        hc_contacts = help_center.get("contacts") or {}
        hc_hay = " ".join(
            [
                help_center.get("headline", ""),
                help_center.get("lead", ""),
                hc_contacts.get("phone_display", ""),
                hc_contacts.get("email_address", ""),
                hc_contacts.get("ticket_note", ""),
                "bantuan faq kontak telepon email hotline remedy",
            ]
            + [f"{f.get('question', '')} {f.get('answer', '')}" for f in help_center.get("faqs", [])]
        ).lower()
        if not q or q in hc_hay:
            results.append(
                {
                    "type": "Bantuan & FAQ",
                    "title": "Pusat Bantuan, FAQ, Telepon & Email",
                    "subtitle": f"{hc_contacts.get('phone_display', '')} · {hc_contacts.get('email_address', '')}".strip(" ·"),
                    "href": "/bantuan",
                }
            )

    return results[:10]


PIC_DIRECTORY_CATEGORIES = ["Semua", "Wholesale", "UMKM", "Trade & Garansi", "Operasional"]


def _name_initials(name: str) -> str:
    clean = (name or "").strip()
    if not clean or clean in {"-", "Belum tersedia"}:
        return "-"
    parts = clean.split()
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return clean[:2].upper()


def _resolve_directory_category(app: dict[str, Any]) -> str:
    if app.get("directory_category"):
        return str(app["directory_category"])
    cat = str(app.get("category", "")).lower()
    if "wholesale" in cat:
        return "Wholesale"
    if "umkm" in cat or "ekspor" in cat:
        return "UMKM"
    if "trade" in cat or "garansi" in cat:
        return "Trade & Garansi"
    return "Operasional"


def _enrich_app_entry(raw: dict[str, Any]) -> dict[str, Any]:
    dir_cat = _resolve_directory_category(raw)
    variant = raw.get("status_variant", "unknown")
    short_status = {"success": "Aktif", "warning": "Maintenance", "danger": "Gangguan"}.get(variant, "Belum tersedia")
    catalog_status = {"success": "Normal", "warning": "Maintenance", "danger": "Gangguan"}.get(variant, "Belum tersedia")
    main_pic = str(raw.get("main_pic") or "Belum tersedia")
    backup_pic = str(raw.get("backup_pic") or "Belum tersedia")
    return {
        **raw,
        "directory_category": dir_cat,
        "status_variant": variant,
        "status": raw.get("status") or "Status belum tersedia",
        "main_pic": main_pic,
        "backup_pic": backup_pic,
        "short_status": short_status,
        "catalog_status": catalog_status,
        "support_model": raw.get("support_model", "Inhouse"),
        "main_initials": _name_initials(main_pic),
        "backup_initials": _name_initials(backup_pic),
    }


def filter_pic_applications(
    portal_data: dict[str, Any],
    query: str = "",
    category: str = "Semua",
) -> list[dict[str, Any]]:
    """Return enriched public PIC directory and catalog entries filtered by query and category."""
    q = (query or "").strip().lower()
    cat_filter = (category or "Semua").strip()
    items: list[dict[str, Any]] = []

    for raw in portal_data.get("applications", []):
        enriched = _enrich_app_entry(raw)
        if cat_filter and cat_filter != "Semua" and enriched["directory_category"].lower() != cat_filter.lower():
            continue

        hay = " ".join(
            [
                str(enriched.get("name", "")),
                str(enriched.get("short_label", "")),
                str(enriched.get("summary", "")),
                str(enriched.get("category", "")),
                enriched["directory_category"],
                str(enriched.get("main_pic", "")),
                str(enriched.get("backup_pic", "")),
                str(enriched.get("support_model", "")),
            ]
        ).lower()
        if q and q not in hay:
            continue

        items.append(enriched)

    return items


def get_app_detail_context(portal_data: dict[str, Any], slug: str) -> Optional[dict[str, Any]]:
    """Return merged public application metadata + rich detail page data by slug."""
    detail = (portal_data.get("app_details") or {}).get(slug)
    if not detail:
        return None

    apps = [_enrich_app_entry(a) for a in portal_data.get("applications", [])]
    current = next((a for a in apps if a.get("slug") == slug), None)
    if not current:
        return None

    return {
        "app": current,
        "detail": detail,
        "other_apps": [a for a in apps if a.get("slug") != slug][:3],
    }


KABAR_CATEGORIES = ["Semua", "Info Rilis & Pembaruan", "Jadwal Pemeliharaan", "Tips & Edukasi"]
MAINTENANCE_FILTER_OPTIONS = ["Semua", "Terjadwal", "Selesai"]


def _all_kabar_articles(portal_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Return normalized list of public articles, falling back to news_tabs if GAS only sends news_tabs."""
    articles = list(portal_data.get("kabar_articles") or [])
    if articles:
        return articles

    seen: set[str] = set()
    fallback: list[dict[str, Any]] = []
    tab_cat_map = {
        "Info Rilis": "Info Rilis & Pembaruan",
        "Jadwal Pemeliharaan": "Jadwal Pemeliharaan",
        "Tips & Edukasi": "Tips & Edukasi",
    }
    for tab in portal_data.get("news_tabs", []):
        default_cat = tab_cat_map.get(tab.get("label", ""), "Info Rilis & Pembaruan")
        for item in tab.get("items", []):
            slug = item.get("slug", "")
            if not slug or slug in seen:
                continue
            seen.add(slug)
            fallback.append(
                {
                    **item,
                    "category": item.get("category") or tab_cat_map.get(item.get("badge", ""), default_cat),
                    "author": item.get("author", "Dept. IT DCP · Divisi IT APS"),
                    "read_time": item.get("read_time", "3 menit baca"),
                    "paragraphs": item.get("paragraphs") or [item.get("summary", "")],
                    "key_points": item.get("key_points") or [],
                }
            )
    return fallback


def filter_kabar_articles(
    portal_data: dict[str, Any],
    query: str = "",
    category: str = "Semua",
) -> list[dict[str, Any]]:
    """Filter Kabar & Edukasi articles by category pill and keyword query."""
    q = (query or "").strip().lower()
    cat = (category or "Semua").strip()
    matched: list[dict[str, Any]] = []

    for art in _all_kabar_articles(portal_data):
        if cat and cat != "Semua" and str(art.get("category", "")).lower() != cat.lower():
            continue
        hay = " ".join(
            [
                str(art.get("title", "")),
                str(art.get("summary", "")),
                str(art.get("badge", "")),
                str(art.get("category", "")),
                str(art.get("app_name", "")),
            ]
        ).lower()
        if q and q not in hay:
            continue
        matched.append(art)

    return matched


def get_kabar_article_context(portal_data: dict[str, Any], slug: str) -> Optional[dict[str, Any]]:
    """Return article detail and up to 3 related articles by slug."""
    articles = _all_kabar_articles(portal_data)
    current = next((a for a in articles if a.get("slug") == slug), None)
    if not current:
        return None

    others = [a for a in articles if a.get("slug") != slug]
    same_cat = [a for a in others if a.get("category") == current.get("category")]
    diff_cat = [a for a in others if a.get("category") != current.get("category")]
    related = (same_cat + diff_cat)[:3]

    return {
        "article": current,
        "related_articles": related,
    }


def _plain_status_note(app: dict[str, Any]) -> str:
    if app.get("status_note"):
        return str(app["status_note"])
    variant = app.get("status_variant", "unknown")
    if variant == "warning":
        return "Pemeliharaan terencana di luar jam kerja utama; layanan inti tetap terpantau tim siaga."
    if variant == "danger":
        return "Sedang dalam penanganan prioritas oleh tim L2/L3 Dept. IT DCP sesuai target SLA."
    if variant == "success":
        return "Layanan tercatat berjalan normal pada sumber status."
    return "Status layanan belum tersedia dari sumber data."


def get_status_layanan_context(portal_data: dict[str, Any]) -> dict[str, Any]:
    """Build plain-language Status Layanan context without raw technical logs."""
    apps = []
    for raw in portal_data.get("applications", []):
        enriched = _enrich_app_entry(raw)
        enriched["status_note"] = _plain_status_note(enriched)
        apps.append(enriched)

    total = len(apps)
    normal_count = sum(1 for a in apps if a.get("status_variant") == "success")
    maint_count = sum(1 for a in apps if a.get("status_variant") == "warning")
    incident_count = sum(1 for a in apps if a.get("status_variant") == "danger")

    unknown_count = total - normal_count - maint_count - incident_count
    if incident_count > 0:
        level = "danger"
        headline = f"{incident_count} Layanan Dalam Penanganan Prioritas"
        subtitle = "Tim Dept. IT DCP bersama unit terkait sedang memulihkan layanan sesuai target SLA."
    elif maint_count > 0:
        level = "warning"
        headline = f"Operasional Terkendali · {maint_count} Pemeliharaan Terjadwal"
        subtitle = f"{normal_count} dari {total} layanan berjalan normal; jendela pemeliharaan terencana tetap terpantau."
    elif unknown_count or not total:
        level = "unknown"
        headline = "Status layanan belum tersedia"
        subtitle = "Data pemantauan langsung belum diterima dari sumber status layanan."
    else:
        level = "success"
        headline = "Semua Sistem Berjalan Normal"
        subtitle = f"Seluruh {total} aplikasi layanan utama beroperasi stabil dan terpantau penuh."

    schedules = list(portal_data.get("maintenance_schedules") or [])
    upcoming_count = sum(1 for s in schedules if s.get("status") != "Selesai")

    return {
        "apps": apps,
        "summary": {
            "total": total,
            "normal_count": normal_count,
            "maintenance_count": maint_count,
            "incident_count": incident_count,
            "unknown_count": unknown_count,
            "upcoming_maintenance_count": upcoming_count,
            "level": level,
            "headline": headline,
            "subtitle": subtitle,
        },
        "last_updated": portal_data.get("last_updated", "-"),
    }


def filter_maintenance_schedules(
    portal_data: dict[str, Any],
    status: str = "Semua",
    query: str = "",
) -> list[dict[str, Any]]:
    """Filter maintenance agenda list by status and keyword."""
    q = (query or "").strip().lower()
    st = (status or "Semua").strip()
    items: list[dict[str, Any]] = []

    for sched in portal_data.get("maintenance_schedules", []):
        if st and st != "Semua" and str(sched.get("status", "")).lower() != st.lower():
            continue
        hay = " ".join(
            [
                str(sched.get("title", "")),
                str(sched.get("app_name", "")),
                str(sched.get("impact_note", "")),
                str(sched.get("full_date", "")),
            ]
        ).lower()
        if q and q not in hay:
            continue
        items.append(sched)

    return items
