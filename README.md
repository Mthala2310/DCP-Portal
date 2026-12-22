# DCP Portal

DCP Portal membantu tim IT Delivery Channel, Payment & Integration System mengakses informasi layanan dan memantau pekerjaan harian melalui satu website. Portal memiliki halaman informasi publik dan Team Workspace yang hanya bisa diakses setelah login.

Data pekerjaan diambil dari Google Sheets. File Excel sumber dapat disinkronkan ke spreadsheet melalui Google Apps Script. Akun login, sesi, dan audit log disimpan di SQLite. Saat Google Sheets tidak dapat diakses, Workspace menampilkan pemberitahuan dan daftar kosong. Perubahan data hanya dianggap berhasil setelah dikonfirmasi Apps Script.

## Fitur

- Public Portal: profil departemen, katalog aplikasi, informasi layanan, berita, dan pemeliharaan.
- Overview: ringkasan progres pekerjaan tim.
- Daily Work: rekap tahunan, aktivitas, To-Do, meeting, ticket, dan SLA.
- Requests & Releases: SR IFM, referensi SR/MR, dan BA Deployment.
- System Health: Maximize Uptime dan Capacity Planning.
- Directory & Notes: Handover, OFI, dan List Aplikasi.
- Settings: pengelolaan akun dan audit log untuk Admin.
- Filter, pencarian, ekspor Excel, serta Reload Sheet dan Reload Excel dari navbar.

Handover dan OFI masih membutuhkan penataan data di Google Sheets. List Aplikasi di Workspace menunggu sumber data berbentuk tabel yang dapat dibaca.

## Teknologi

- Python, FastAPI, dan Uvicorn
- Jinja2, Tailwind CSS, HTMX, Alpine.js, dan AOS
- Google Apps Script, Google Sheets, dan Google Drive
- SQLite
- openpyxl untuk ekspor file Excel

Versi paket Python ada di [requirements.txt](requirements.txt). Proyek dikembangkan menggunakan Python 3.10.6.

## Struktur proyek

| Lokasi | Fungsi |
| --- | --- |
| [main.py](main.py) | Entry point FastAPI dan konfigurasi router |
| [core/](core/) | Konfigurasi, database, autentikasi, dan cache |
| [routers/](routers/) | Endpoint halaman, login, Workspace, dan aksi pengguna |
| [services/](services/) | Pengolahan data, integrasi Apps Script, dan pengelolaan akun |
| [apps_script/Code.gs](apps_script/Code.gs) | API Google Apps Script dan sinkronisasi Excel |
| [templates/](templates/) | Halaman HTML, layout, dan partial Jinja2 |
| [static/](static/) | Aset gambar untuk tampilan website |
| [tests/](tests/) | Pengujian akun, hak akses, dan sinkronisasi |
| [requirements.txt](requirements.txt) | Daftar dependensi Python |
| [.env.example](.env.example) | Contoh konfigurasi environment |

## Menjalankan aplikasi

Langkah berikut menggunakan PowerShell pada Windows. Buka terminal di folder proyek setelah mengunduh source code.

1. Buat virtual environment dan instal dependensi.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Buat file konfigurasi lokal jika belum tersedia.

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

3. Sesuaikan isi .env dengan konfigurasi yang diberikan pengelola.

   ```dotenv
   APP_ENV=development
   APP_TITLE=DCP Portal
   GAS_URL=
   GAS_API_KEY=
   SQLITE_PATH=data/dcp_portal.db
   CACHE_TTL_ACTIVE=180
   CACHE_TTL_STATIC=900
   ```

   GAS_URL adalah URL Web App Apps Script yang berakhiran /exec. GAS_API_KEY harus sama dengan properti GAS_API_KEY pada project Apps Script. Nilai asli diperoleh dari pengelola.

4. Untuk instalasi baru dengan database kosong, buat akun Admin pertama.

   ```powershell
   .\.venv\Scripts\python.exe -m services.account_migration bootstrap-admin --username admin --name "Admin DCP"
   ```

   Terminal akan meminta password minimal 12 karakter. Jika database sudah memiliki Admin aktif, gunakan akun tersebut.

5. Jalankan server.

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn main:app --reload
   ```

   Buka [localhost:8000](http://127.0.0.1:8000) di browser. Halaman login tersedia di /login dan Team Workspace di /workspace. Pemeriksaan layanan dapat dilakukan melalui /health.

## Integrasi Google Sheets

Gunakan spreadsheet master yang sudah memiliki struktur tab sesuai aplikasi. Buka Extensions > Apps Script dari spreadsheet tersebut, lalu gunakan isi apps_script/Code.gs.

Aktifkan Advanced Drive Service (Drive API v3) untuk fitur sinkronisasi Excel. Di Project Settings, pastikan Script Properties GAS_API_KEY dan SOURCE_EXCEL_FILE_ID sudah terisi. Deploy script sebagai Web App, lalu masukkan URL /exec dan API key ke file .env.

Jika menggunakan deployment yang sudah ada, minta URL dan konfigurasi yang berlaku kepada pengelola. Setelah aplikasi berjalan, periksa salah satu modul dan cocokkan datanya dengan spreadsheet master.

- Reload Sheet membersihkan cache agar permintaan berikutnya membaca data terbaru.
- Reload Excel menyalin data Excel sumber ke tab raw spreadsheet master. Perubahan langsung pada tab raw dapat tertimpa saat sinkronisasi.

## Akun dan data lokal

SQLite menggunakan data/dcp_portal.db secara default. Admin dapat mengelola akun dari menu User Management. Viewer dapat melihat data, menggunakan filter, ekspor laporan, serta tombol pembaruan data.

Jika melakukan instalasi dari sistem lama yang masih menyimpan akun di tab _Users, pengelola dapat menjalankan perintah berikut setelah koneksi Apps Script tersedia.

```powershell
.\.venv\Scripts\python.exe -m services.account_migration import-gas
.\.venv\Scripts\python.exe -m services.account_migration import-audit
```

Impor akun dijalankan pada database kosong dan hanya sekali per database. Password lama diverifikasi melalui GAS pada login pertama, lalu disimpan dalam bentuk hash scrypt di SQLite. Untuk instalasi yang sudah memakai SQLite, gunakan database yang diberikan pengelola melalui jalur internal atau buat akun baru sesuai kebutuhan.

## Pengujian

Dari folder proyek, jalankan pengujian Python dan JavaScript berikut.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
node --test --test-isolation=none tests/sync_excel.test.js
```

Pengujian memakai database sementara dan simulasi Apps Script. Pemeriksaan integrasi dengan spreadsheet asli perlu dilakukan secara terpisah.

## Penyimpanan file proyek

Simpan .env, database SQLite, file Excel sumber, hasil ekspor, backup, serta dokumen yang memuat konfigurasi internal di tempat penyimpanan yang memiliki akses terbatas. File-file tersebut tidak perlu masuk repository. Gunakan .env.example sebagai acuan konfigurasi.

Untuk database yang sedang digunakan, buat cadangan melalui fitur backup SQLite agar isi transaksi ikut tersalin secara konsisten.

