# Implementation Plan (v3.3 – Tahap 1): Alat Digitasi Label Latih di Streamlit

**Proyek induk:** Hybrid Moving Average + Random Forest (Sentinel-1 + Sentinel-2) untuk deteksi sawah semua fase, Kabupaten Badung (2018 vs 2024)
**Lingkup tahap ini:** Membangun **alat digitasi poligon berbasis Streamlit** (Opsi C) untuk membuat label latih/uji yang akan dipakai Random Forest pada Tahap 2.
**Di luar lingkup tahap ini:** Unduhan deret waktu S1/S2, ekstraksi fitur, dan pelatihan Random Forest. Rencananya dibuat terpisah setelah label terkumpul.

---

## 1. Tujuan

1. Anda bisa **menggambar poligon contoh lahan** langsung di browser di atas ESRI World Imagery, tanpa instal QGIS.
2. Setiap poligon **langsung tervalidasi dan tersimpan** ke `data/labels/labels_training.geojson` dengan atribut yang siap dipakai Random Forest.
3. Alat menampilkan **panduan visual** (citra Sentinel-2 2018/2024, hasil deteksi v3.2, batas kecamatan) dan **progres target per kelas & per kecamatan** agar sebaran label merata (syarat spatial cross-validation).

Lingkungan sudah terverifikasi: `streamlit 1.52.2`, `folium 0.20.0` (plugin `Draw` tersedia), `streamlit-folium`, `scikit-learn 1.8.0`.

---

## 2. Lokasi & Struktur Folder

Folder proyek baru **`BADUNG_SAWAH_HYBRID_ML/`** (v3.3) di dalam workspace. Data dari v3.2 dipakai ulang lewat path di `config.py`, tidak disalin ulang (komposit ±120 MB per tahun).

```text
BADUNG_SAWAH_HYBRID_ML/
├── implementation_plan.md
├── config.py                         # Path, kelas label, warna, target, aturan validasi
├── requirements.txt
├── labeling/
│   ├── app_digitasi.py               # Aplikasi Streamlit alat digitasi
│   └── label_store.py                # Muat/simpan/validasi/backup label (tanpa Streamlit, bisa diuji)
├── scripts/
│   ├── 00_prepare_label_guides.py    # Buat overlay panduan (PNG EPSG:4326) + grid blok CV
│   ├── 01_label_qc.py                # Laporan kualitas & sebaran label
│   └── test_label_store.py           # Uji otomatis fungsi validasi & penyimpanan
├── data/
│   ├── boundary/                     # badung_boundary.geojson, badung_kecamatan.geojson, sawah.geojson
│   ├── guides/                       # Overlay PNG + bounds JSON, grid_blok_cv.geojson
│   └── labels/
│       ├── labels_training.geojson   # Label utama (WGS84)
│       └── backup/                   # Salinan bertanggal setiap kali simpan
└── output/
    └── labels/                       # label_qc_summary.csv, peta sebaran label
```

Sumber data yang dirujuk dari v3.2 (`BADUNG_SAWAH_2018_2024/`):
- `data/processed/composite_2018_oct_buffered.tif`, `composite_2024_oct_buffered.tif`
- `data/results/sawah_2018.tif`, `sawah_2024.tif`

---

## 3. Skema Kelas Label

| `kelas_id` | `kelas` | Warna | Target poligon | Catatan digitasi |
|:---:|---|---|:---:|---|
| 1 | Sawah (semua fase) | `#2ecc71` | 40–50 | Pola petak + pematang; fase apa pun (hijau, tergenang, menguning, panen, bera). Termasuk terasering. |
| 2 | Hutan / Kebun Tahunan | `#1b5e20` | 25–30 | Kanopi rapat/bertekstur, tidak berpetak |
| 3 | Permukiman / Terbangun | `#e74c3c` | 25–30 | Atap, jalan, vila, kolam renang |
| 4 | Badan Air | `#3498db` | 10–15 | Waduk, sungai lebar, tambak, muara |
| 5 | Tanah Terbuka / Lainnya | `#f39c12` | 15–20 | Lahan urukan, lapangan, tegalan |

---

## 4. Skema Atribut `labels_training.geojson` (EPSG:4326)

| Atribut | Tipe | Keterangan |
|---|---|---|
| `label_id` | int | ID unik, bertambah otomatis |
| `kelas_id`, `kelas` | int, str | Sesuai tabel kelas |
| `tahun_ref` | int | Tahun kondisi lahan yang dilabeli: `2024` (default) atau `2018` |
| `kecamatan` | str | Otomatis dari spatial join dengan `badung_kecamatan.geojson` |
| `blok_cv` | str | ID sel grid 2 km × 2 km, untuk spatial cross-validation |
| `luas_ha` | float | Luas setelah buffer ke dalam (UTM 50S) |
| `n_piksel_10m` | int | Perkiraan jumlah piksel Sentinel-2 di dalam poligon |
| `keyakinan` | str | `tinggi` / `sedang` |
| `sumber` | str | `digitasi_manual` / `sawah_geojson` (impor awal) |
| `catatan` | str | Opsional, misalnya "terasering", "baru panen" |
| `dibuat` | str | Waktu simpan (ISO 8601) |

---

## 5. Rincian Modul

### Modul A — `config.py`
- Path proyek v3.3 dan path sumber v3.2.
- Definisi kelas (id, nama, warna, target).
- Parameter validasi: luas minimum **0,1 Ha** (setelah buffer), buffer ke dalam default **10 m** (bisa diubah di UI), ukuran grid blok CV **2 km**.

### Modul B — `scripts/00_prepare_label_guides.py` (dijalankan sekali)
Membuat overlay ringan agar peta di browser tetap cepat:
1. **True Color Sentinel-2 Okt 2018 & Okt 2024** (B04-B03-B02, stretch persentil 2–98).
2. **False Color Sentinel-2** (B08-B11-B04): vegetasi, air, dan tanah lebih mudah dibedakan.
3. **Deteksi sawah v3.2** 2018 & 2024 sebagai overlay transparan, sebagai panduan dan bukan kebenaran.
4. Semua direproyeksi ke EPSG:4326, diperkecil ke resolusi tampilan (±20 m), disimpan sebagai PNG + JSON bounds di `data/guides/`.
5. **Grid blok CV 2 km** di dalam batas Badung → `data/guides/grid_blok_cv.geojson`.

### Modul C — `labeling/label_store.py` (logika inti, tanpa Streamlit)
- `load_labels()` / `save_labels()`: tulis atomik (file sementara lalu rename) + **backup bertanggal** di `data/labels/backup/`.
- `validate_polygon(geom, kelas_id, labels)`. Aturannya:
  1. Geometri valid dan bertipe Polygon (persegi/poligon).
  2. Berada di dalam batas Kabupaten Badung.
  3. Setelah **buffer ke dalam 10 m**, luas ≥ 0,1 Ha.
  4. **Tidak tumpang tindih** dengan label lain berkelas berbeda; jika kelasnya sama, diberi peringatan saja.
- `enrich_attributes()`: isi otomatis `kecamatan`, `blok_cv`, `luas_ha`, `n_piksel_10m`, `dibuat`.
- `delete_label(label_id)`, `undo_last()`.
- `import_sawah_geojson()`: impor 37 petak dari `sawah.geojson` sebagai kelas Sawah (`sumber = sawah_geojson`), sekali saja dan opsional.

### Modul D — `labeling/app_digitasi.py` (Streamlit)

**Sidebar:**
- Pilihan **kelas aktif** (radio berwarna) dan **tahun referensi** (2024/2018).
- **Lompat ke kecamatan** (zoom otomatis).
- Toggle layer: ESRI World Imagery (default), S2 True Color 2018/2024, S2 False Color, deteksi v3.2, batas kecamatan, grid blok CV, label yang sudah ada.
- Opsi buffer ke dalam (0 / 10 / 20 m) dan tingkat keyakinan.
- **Progres target:** bar per kelas dan matriks kelas × kecamatan (sel kosong disorot).

**Area peta (Folium + `Draw` via `st_folium`):**
- Alat gambar hanya **Polygon** dan **Rectangle**, plus edit/hapus sebelum disimpan.
- Label yang sudah tersimpan tampil dengan warna kelasnya.
- Tombol **"Simpan Poligon"** menjalankan validasi, lalu menampilkan pesan sukses atau alasan penolakan, dan membersihkan gambar di peta (reset `key` peta).

**Panel bawah:**
- Tabel label (filter per kelas/kecamatan) dengan tombol **Hapus** per baris dan **Undo**.
- Tombol **Unduh `labels_training.geojson`**.
- Expander **"Panduan Digitasi"**: ciri visual tiap kelas, khususnya sawah di fase menguning, panen, dan bera, serta aturan "gambar masuk ke dalam petak".

**Fitur opsional "Titik Saran"** (dibantu mode stratifikasi):
- Membangkitkan titik acak per kecamatan, terutama di area tempat **deteksi v3.2 2018 dan 2024 berbeda** (kandidat sawah fase panen/bera atau alih fungsi).
- Klik titik → peta zoom ke lokasi → Anda menilai dan menggambar label. Ini mempercepat pengumpulan contoh pada fase yang sulit.

### Modul E — `scripts/01_label_qc.py`
- Ringkasan jumlah poligon, luas, dan piksel per kelas × kecamatan × `blok_cv`.
- Cek tumpang tindih, poligon terlalu kecil, dan blok CV yang hanya berisi satu kelas.
- Output: `output/labels/label_qc_summary.csv` dan `output/labels/peta_sebaran_label.png`.
- Status "siap latih" jika semua kelas memenuhi target minimum dan tersebar di ≥ 4 kecamatan.

---

## 6. Alur Kerja Pengguna

```mermaid
flowchart LR
    A["Jalankan 00_prepare_label_guides.py"] --> B["streamlit run labeling/app_digitasi.py"]
    B --> C["Pilih kelas + kecamatan"]
    C --> D["Gambar poligon di ESRI"]
    D --> E{"Validasi"}
    E -- "Lolos" --> F["Tersimpan + backup"]
    E -- "Ditolak" --> D
    F --> G{"Target tercapai?"}
    G -- "Belum" --> C
    G -- "Ya" --> H["Jalankan 01_label_qc.py"]
    H --> I["Siap Tahap 2: Random Forest"]
```

Perkiraan waktu digitasi untuk Anda: **±2–3 jam** untuk 120–150 poligon.

---

## 7. Rencana Verifikasi

1. **Uji otomatis** `scripts/test_label_store.py`:
   - Poligon di luar Badung ditolak.
   - Poligon < 0,1 Ha setelah buffer ditolak.
   - Tumpang tindih beda kelas ditolak.
   - Simpan → muat ulang menghasilkan data identik, dan file backup terbentuk.
   - `kecamatan` dan `blok_cv` terisi benar untuk titik uji yang diketahui.
2. **Uji aplikasi:** menjalankan `streamlit run labeling/app_digitasi.py`, lalu browser subagent memeriksa bahwa peta, layer panduan, sidebar, tabel, dan tombol tampil tanpa error.
3. **Uji gambar poligon:** dilakukan oleh Anda sendiri, karena menggambar dengan mouse di peta sulit diotomasi andal. Cukup 2–3 poligon percobaan; saya bantu cek isinya di `labels_training.geojson`.

---

## 8. Langkah Eksekusi

- [ ] **1.** Buat folder `BADUNG_SAWAH_HYBRID_ML/`, salin batas wilayah dan `sawah.geojson`.
- [ ] **2.** Tulis `config.py`, `requirements.txt`, `label_store.py`, dan uji otomatisnya; jalankan uji.
- [ ] **3.** Tulis dan jalankan `00_prepare_label_guides.py` (overlay panduan + grid blok CV).
- [ ] **4.** Tulis `app_digitasi.py`, jalankan di port baru (misalnya `8503`), verifikasi tampilan.
- [ ] **5.** Tulis `01_label_qc.py` dan uji dengan label percobaan.
- [ ] **6.** Serahkan alat ke Anda untuk mulai digitasi.

---

## 9. Hal yang Perlu Anda Putuskan

1. **Lokasi:** folder baru `BADUNG_SAWAH_HYBRID_ML/` (usulan), atau ditambahkan sebagai halaman di dalam `BADUNG_SAWAH_2018_2024/`?
2. **Label 2018:** didigitasi sekarang juga (memakai overlay S2 2018 dan Google Earth historis, sebagai data validasi 2018), atau fokus label 2024 dulu?
3. **Impor `sawah.geojson`** (37 petak) sebagai label Sawah awal: ya/tidak?
4. **Fitur "Titik Saran"**: ikut dibangun sekarang, atau menyusul?
