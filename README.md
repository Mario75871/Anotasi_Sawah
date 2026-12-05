# Alat Digitasi Label Latih Lahan Sawah — Kabupaten Badung (v3.3 Tahap 1)

Alat digitasi poligon interaktif berbasis **Streamlit + Folium Draw** untuk menyusun dataset label latih & uji (*ground truth*) pada proyek **Hybrid Spatial Moving Average + Random Forest (Sentinel-1 + Sentinel-2)** di Kabupaten Badung, Bali.

Fokus Tahap 1 adalah mengumpulkan sampel poligon representatif untuk 5 kelas tutupan lahan — termasuk lahan sawah pada seluruh fase tanam (tergenang, menghijau, menguning, baru panen, dan bera) — sebelum masuk ke Tahap 2 (ekstraksi deret waktu Sentinel-1/2 dan pelatihan Random Forest).

---

## Fitur Utama

- **Digitasi langsung di browser** di atas *basemap* **ESRI World Imagery** (resolusi tinggi) menggunakan alat gambar *Polygon* & *Rectangle*.
- **Overlay panduan visual:** citra Sentinel-2 True Color & False Color (NIR-SWIR-Red) Oktober 2018 & 2024, hasil deteksi v3.2, batas 6 kecamatan, serta grid blok *Spatial Cross-Validation* (`2 km × 2 km`).
- **Titik Saran Stratifikasi:** melompat otomatis ke 60 titik kandidat lintas 6 kecamatan (diprioritaskan di area perbedaan deteksi 2018 vs 2024) untuk mempercepat pencarian sawah fase panen/bera.
- **Validasi & penyimpanan otomatis:**
  - *Inward buffer* default **10 m** (dapat diubah 0 / 10 / 20 m) agar tepi piksel Sentinel-2 (10 m) tidak tercampur jalan atau pematang besar.
  - Menolak poligon di luar batas Kabupaten Badung, luas pasca-buffer `< 0,1 Ha`, atau tumpang tindih dengan kelas berbeda.
  - Mengisi otomatis atribut `kecamatan`, `blok_cv`, `luas_ha`, `n_piksel_10m`, dan `dibuat`.
  - Setiap klik **Simpan Poligon** langsung menulis secara atomik ke `data/labels/labels_training.geojson` sekaligus membuat *backup* bertanggal di `data/labels/backup/`.
- **Impor awal opsional:** mendukung impor satu kali dari `data/boundary/sawah.geojson` (37 petak awal).
- **Quality Control (QC):** skrip `scripts/01_label_qc.py` menghasilkan ringkasan kesiapan latih (`output/labels/label_qc_summary.csv`) dan peta sebaran (`output/labels/peta_sebaran_label.png`).

---

## Struktur Direktori

```text
BADUNG_SAWAH_HYBRID_ML/
├── README.md
├── implementation_plan.md
├── config.py                         # Path, skema 5 kelas, warna, target & aturan validasi
├── requirements.txt
├── labeling/
│   ├── app_digitasi.py               # Aplikasi Streamlit alat digitasi
│   └── label_store.py                # Logika muat/simpan/validasi/backup/impor label
├── scripts/
│   ├── 00_prepare_label_guides.py    # Generator overlay PNG panduan, grid blok CV & titik saran
│   ├── 01_label_qc.py                # Laporan QC & peta sebaran label
│   └── test_label_store.py           # Unit test otomatis untuk label_store.py
├── data/
│   ├── boundary/                     # badung_boundary.geojson, badung_kecamatan.geojson, sawah.geojson
│   ├── guides/                       # Overlay PNG (~20m EPSG:4326), guides_metadata.json, grid_blok_cv.geojson, titik_saran.geojson
│   └── labels/
│       ├── labels_training.geojson   # Dataset label utama (WGS84 / EPSG:4326)
│       └── backup/                   # Salinan backup bertanggal otomatis
└── output/
    └── labels/                       # label_qc_summary.csv, peta_sebaran_label.png
```

---

## Skema 5 Kelas Label

| `kelas_id` | Kelas | Warna | Target Poligon | Panduan Visual |
|:---:|---|---|:---:|---|
| `1` | Sawah (semua fase) | `#2ecc71` | 40–50 | Pola petak & pematang pada fase apa pun (tergenang, hijau, menguning, panen, bera), termasuk terasering |
| `2` | Hutan / Kebun Tahunan | `#1b5e20` | 25–30 | Kanopi rapat/bertekstur kasar (hutan, kebun kelapa/cengkeh/kopi), tidak berpetak sawah |
| `3` | Permukiman / Terbangun | `#e74c3c` | 25–30 | Atap bangunan, perumahan, vila tropis, jalan beraspal, area parkir |
| `4` | Badan Air | `#3498db` | 10–15 | Waduk, sungai lebar, tambak, muara, danau permanen |
| `5` | Tanah Terbuka / Lainnya | `#f39c12` | 15–20 | Lahan urukan kapur, proyek *cut & fill*, lapangan rumput/golf, tegalan kering |

---

## Cara Menjalankan

### 1. Instalasi Pustaka
Pastikan Python 3.10+ terpasang, lalu instal dependensi:
```powershell
pip install -r requirements.txt
```

### 2. Siapkan Overlay Panduan & Grid CV (Cukup Sekali)
*(Menggunakan data komposit & raster dari proyek `../BADUNG_SAWAH_2018_2024/`)*
```powershell
python scripts/00_prepare_label_guides.py
```

### 3. Jalankan Aplikasi Digitasi Streamlit
```powershell
streamlit run labeling/app_digitasi.py --server.port 8503
```
Lalu buka **`http://localhost:8503`** di browser.

### 4. Jalankan Quality Control (QC) Label
Setelah mengumpulkan label, cek status kesiapan dan sebarannya:
```powershell
python scripts/01_label_qc.py
```

### 5. Jalankan Unit Test Validasi
```powershell
python scripts/test_label_store.py
```

---

## Panduan Singkat Penggunaan

1. **Tidak perlu melabeli seluruh wilayah:** cukup ambil contoh (*sampel*) yang tersebar merata di 6 kecamatan.
2. **Simpan progres:** setiap kali selesai menggambar 1 atau beberapa poligon, klik **💾 Simpan Poligon**. Progres langsung tersimpan ke `data/labels/labels_training.geojson` dan otomatis muncul kembali saat aplikasi dibuka lagi nanti.
3. **Tombol Unduh GeoJSON:** digunakan hanya jika Anda ingin mengambil salinan `labels_training.geojson` ke folder *Downloads* (misalnya untuk cadangan ke Google Drive, dibuka di QGIS, atau diunggah ke BHUMI ATR/BPN).
4. **Siap Tahap 2:** setelah sebaran kelas dan kecamatan mencukupi (cek lewat `scripts/01_label_qc.py`), dataset `data/labels/labels_training.geojson` siap digunakan untuk melatih model **Random Forest** berbasis fitur deret waktu **Sentinel-1 + Sentinel-2 + Hybrid Moving Average**.
