"""
Konfigurasi Terpusat v3.3 (Tahap 1: Alat Digitasi Label Latih)
==============================================================
Proyek Hybrid Moving Average + Random Forest (Sentinel-1 + Sentinel-2)
Deteksi Lahan Sawah Semua Fase - Kabupaten Badung, Bali.
"""

from pathlib import Path

# ============================================================================
# PATH PROYEK v3.3
# ============================================================================
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
BOUNDARY_DIR = DATA_DIR / "boundary"
GUIDES_DIR = DATA_DIR / "guides"
LABELS_DIR = DATA_DIR / "labels"
LABELS_BACKUP_DIR = LABELS_DIR / "backup"
OUTPUT_LABELS_DIR = PROJECT_ROOT / "output" / "labels"

# Path data sumber dari v3.2 (dipakai ulang tanpa salin file besar)
V32_ROOT = PROJECT_ROOT.parent / "BADUNG_SAWAH_2018_2024"
V32_COMPOSITE_2018 = V32_ROOT / "data" / "processed" / "composite_2018_oct_buffered.tif"
V32_COMPOSITE_2024 = V32_ROOT / "data" / "processed" / "composite_2024_oct_buffered.tif"
V32_SAWAH_2018_TIF = V32_ROOT / "data" / "results" / "sawah_2018.tif"
V32_SAWAH_2024_TIF = V32_ROOT / "data" / "results" / "sawah_2024.tif"

# Berkas Batas & Ground Truth Awal
BOUNDARY_FILE = BOUNDARY_DIR / "badung_boundary.geojson"
KECAMATAN_FILE = BOUNDARY_DIR / "badung_kecamatan.geojson"
SAWAH_INITIAL_GEOJSON = BOUNDARY_DIR / "sawah.geojson"

# Berkas Label Utama & QC
LABELS_FILE = LABELS_DIR / "labels_training.geojson"
LABEL_QC_CSV = OUTPUT_LABELS_DIR / "label_qc_summary.csv"
LABEL_MAP_PNG = OUTPUT_LABELS_DIR / "peta_sebaran_label.png"

# Berkas Panduan Visual & Grid Blok CV
GUIDES_META_JSON = GUIDES_DIR / "guides_metadata.json"
GRID_CV_GEOJSON = GUIDES_DIR / "grid_blok_cv.geojson"
SUGGESTED_POINTS_GEOJSON = GUIDES_DIR / "titik_saran.geojson"

GUIDE_FILES = {
    "s2_rgb_2018": GUIDES_DIR / "s2_rgb_2018.png",
    "s2_rgb_2024": GUIDES_DIR / "s2_rgb_2024.png",
    "s2_falsecolor_2018": GUIDES_DIR / "s2_falsecolor_2018.png",
    "s2_falsecolor_2024": GUIDES_DIR / "s2_falsecolor_2024.png",
    "v32_sawah_2018": GUIDES_DIR / "v32_sawah_2018.png",
    "v32_sawah_2024": GUIDES_DIR / "v32_sawah_2024.png",
}

# ============================================================================
# SKEMA 5 KELAS LABEL
# ============================================================================
CLASSES = {
    1: {
        "kelas_id": 1,
        "kelas": "Sawah (semua fase)",
        "warna": "#2ecc71",
        "target_min": 40,
        "target_max": 50,
        "panduan": "Pola petak + pematang; fase apa pun (hijau, tergenang, menguning, panen, bera). Termasuk terasering.",
    },
    2: {
        "kelas_id": 2,
        "kelas": "Hutan / Kebun Tahunan",
        "warna": "#1b5e20",
        "target_min": 25,
        "target_max": 30,
        "panduan": "Kanopi rapat/bertekstur kasar (hutan, kebun kelapa/cengkeh/kopi), tidak berpetak sawah.",
    },
    3: {
        "kelas_id": 3,
        "kelas": "Permukiman / Terbangun",
        "warna": "#e74c3c",
        "target_min": 25,
        "target_max": 30,
        "panduan": "Atap bangunan, perumahan, vila tropis, jalan beraspal, area parkir/komersial.",
    },
    4: {
        "kelas_id": 4,
        "kelas": "Badan Air",
        "warna": "#3498db",
        "target_min": 10,
        "target_max": 15,
        "panduan": "Waduk, sungai lebar, tambak, muara, danau permanen.",
    },
    5: {
        "kelas_id": 5,
        "kelas": "Tanah Terbuka / Lainnya",
        "warna": "#f39c12",
        "target_min": 15,
        "target_max": 20,
        "panduan": "Lahan urukan kapur, proyek cut & fill, lapangan rumput/golf, tegalan kering non-sawah.",
    },
}

# ============================================================================
# PARAMETER VALIDASI & SPATIAL CV
# ============================================================================
TARGET_EPSG = 32750             # WGS 84 / UTM Zone 50S (Bali)
MIN_AREA_HA = 0.1               # Luas minimum setelah buffer ke dalam (1.000 m2 = 10 piksel 10m)
DEFAULT_INWARD_BUFFER_M = 10.0  # Buffer ke dalam default agar tepi piksel 10m bersih
CV_BLOCK_SIZE_M = 2000.0        # Grid 2 km x 2 km untuk spatial cross-validation
MIN_KECAMATAN_SPREAD = 4        # Syarat minimum sebaran kecamatan per kelas untuk QC siap latih

ESRI_IMAGERY_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "World_Imagery/MapServer/tile/{z}/{y}/{x}"
)
