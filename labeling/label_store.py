"""
Modul Inti Pengelolaan & Validasi Label Latih (Tanpa Dependensi Streamlit)
==========================================================================
Menyediakan muat/simpan atomik + backup bertanggal, validasi geometri
(di dalam Badung, buffer ke dalam, luas >= 0.1 Ha, larangan tumpang tindih
beda kelas), pengisian atribut otomatis (kecamatan, blok_cv, luas_ha,
n_piksel_10m), hapus/undo, serta impor awal sawah.geojson.
"""

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import tempfile

import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon, MultiPolygon, shape
from shapely.validation import make_valid

import config

LABEL_COLUMNS = [
    "label_id",
    "kelas_id",
    "kelas",
    "tahun_ref",
    "kecamatan",
    "blok_cv",
    "luas_ha",
    "n_piksel_10m",
    "keyakinan",
    "sumber",
    "catatan",
    "dibuat",
    "geometry",
]


def empty_labels_gdf() -> gpd.GeoDataFrame:
    """Buat GeoDataFrame kosong dengan skema lengkap EPSG:4326."""
    return gpd.GeoDataFrame(columns=LABEL_COLUMNS, geometry="geometry", crs="EPSG:4326")


def load_labels(path: Path = config.LABELS_FILE) -> gpd.GeoDataFrame:
    """Muat labels_training.geojson atau kembalikan GeoDataFrame kosong jika belum ada."""
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return empty_labels_gdf()

    gdf = gpd.read_file(path)
    if gdf.empty:
        return empty_labels_gdf()

    if gdf.crs is None:
        gdf = gdf.set_crs(epsg=4326)
    elif gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)

    for col in LABEL_COLUMNS:
        if col not in gdf.columns:
            gdf[col] = None
    gdf["label_id"] = gdf["label_id"].astype(int)
    gdf["kelas_id"] = gdf["kelas_id"].astype(int)
    gdf["tahun_ref"] = gdf["tahun_ref"].astype(int)
    gdf["n_piksel_10m"] = gdf["n_piksel_10m"].astype(int)
    gdf["luas_ha"] = gdf["luas_ha"].astype(float)
    gdf["dibuat"] = gdf["dibuat"].astype(str)
    gdf["catatan"] = gdf["catatan"].fillna("").astype(str)
    return gdf[LABEL_COLUMNS].reset_index(drop=True)


def save_labels(
    gdf: gpd.GeoDataFrame,
    path: Path = config.LABELS_FILE,
    backup_dir: Path | None = config.LABELS_BACKUP_DIR,
) -> Path | None:
    """
    Simpan GeoDataFrame secara atomik (tulis ke file sementara lalu replace)
    dan buat salinan backup bertanggal di backup_dir.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    out_gdf = gdf.copy()
    if out_gdf.crs is None:
        out_gdf = out_gdf.set_crs(epsg=4326)
    elif out_gdf.crs.to_epsg() != 4326:
        out_gdf = out_gdf.to_crs(epsg=4326)

    # Tulis atomik di direktori yang sama agar os.replace aman lintas-drive
    fd, tmp_name = tempfile.mkstemp(prefix=".labels_tmp_", suffix=".geojson", dir=str(path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        out_gdf.to_file(tmp_path, driver="GeoJSON")
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    backup_path = None
    if backup_dir is not None:
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup_path = backup_dir / f"labels_training_{stamp}.geojson"
        shutil.copy2(path, backup_path)

    return backup_path


def _to_utm_geom(geom_wgs84):
    return gpd.GeoSeries([geom_wgs84], crs="EPSG:4326").to_crs(epsg=config.TARGET_EPSG).iloc[0]


def _to_wgs_geom(geom_utm):
    return gpd.GeoSeries([geom_utm], crs=f"EPSG:{config.TARGET_EPSG}").to_crs(epsg=4326).iloc[0]


def _extract_polygon(geom):
    """Pastikan geometri bertipe Polygon / MultiPolygon yang valid."""
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    if isinstance(geom, (Polygon, MultiPolygon)):
        return geom
    if geom.geom_type == "GeometryCollection":
        polys = [g for g in geom.geoms if isinstance(g, (Polygon, MultiPolygon)) and not g.is_empty]
        if not polys:
            return None
        return max(polys, key=lambda g: g.area)
    return None


def validate_polygon(
    geom_wgs84,
    kelas_id: int,
    existing_gdf: gpd.GeoDataFrame,
    inward_buffer_m: float = config.DEFAULT_INWARD_BUFFER_M,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    min_area_ha: float = config.MIN_AREA_HA,
):
    """
    Validasi poligon sebelum disimpan:
      1. Valid & bertipe Polygon/MultiPolygon
      2. Terapkan buffer ke dalam (inward_buffer_m) pada UTM 50S
      3. Harus berada di dalam batas Kabupaten Badung
      4. Luas setelah buffer >= min_area_ha (0.1 Ha)
      5. Tidak boleh tumpang tindih dengan label kelas berbeda (kelas sama -> warning)

    Return: (ok: bool, buffered_wgs84, metrics: dict, messages: list[str])
    """
    messages = []
    if kelas_id not in config.CLASSES:
        return False, None, {}, [f"kelas_id tidak dikenal: {kelas_id}"]

    poly = _extract_polygon(geom_wgs84)
    if poly is None or poly.is_empty:
        return False, None, {}, ["Geometri harus berupa Polygon/Rectangle yang valid dan tidak kosong."]

    geom_utm = _to_utm_geom(poly)
    if inward_buffer_m > 0:
        buffered_utm = geom_utm.buffer(-float(inward_buffer_m))
        buffered_utm = _extract_polygon(buffered_utm)
        if buffered_utm is None or buffered_utm.is_empty:
            return (
                False,
                None,
                {},
                [f"Poligon terlalu sempit: habis setelah buffer ke dalam {inward_buffer_m:.0f} m."],
            )
    else:
        buffered_utm = geom_utm

    area_m2 = float(buffered_utm.area)
    luas_ha = area_m2 / 10000.0
    n_px = int(round(area_m2 / 100.0))

    # Cek berada di dalam Kabupaten Badung
    if boundary_gdf is None and config.BOUNDARY_FILE.exists():
        boundary_gdf = gpd.read_file(config.BOUNDARY_FILE)
    if boundary_gdf is not None and not boundary_gdf.empty:
        bound_utm = boundary_gdf.to_crs(epsg=config.TARGET_EPSG).union_all()
        inside_ratio = buffered_utm.intersection(bound_utm).area / area_m2 if area_m2 > 0 else 0.0
        if inside_ratio < 0.99:
            return (
                False,
                None,
                {"luas_ha": round(luas_ha, 4), "n_piksel_10m": n_px},
                ["Poligon berada di luar batas administratif Kabupaten Badung."],
            )

    # Cek luas minimum
    if luas_ha < min_area_ha:
        return (
            False,
            None,
            {"luas_ha": round(luas_ha, 4), "n_piksel_10m": n_px},
            [f"Luas poligon setelah buffer ({luas_ha:.3f} Ha) kurang dari batas minimum {min_area_ha:.2f} Ha."],
        )

    # Cek tumpang tindih dengan label yang sudah tersimpan
    if existing_gdf is not None and not existing_gdf.empty:
        existing_utm = existing_gdf.to_crs(epsg=config.TARGET_EPSG)
        same_class_ids = []
        for _, row in existing_utm.iterrows():
            other = row.geometry
            if other is None or other.is_empty:
                continue
            inter_area = buffered_utm.intersection(other).area
            if inter_area > 1.0:  # > 1 m2 dianggap tumpang tindih nyata
                if int(row["kelas_id"]) != int(kelas_id):
                    return (
                        False,
                        None,
                        {"luas_ha": round(luas_ha, 4), "n_piksel_10m": n_px},
                        [
                            f"Tumpang tindih ({inter_area:.0f} m²) dengan label #{int(row['label_id'])} "
                            f"berkelas berbeda ({row['kelas']})."
                        ],
                    )
                same_class_ids.append(int(row["label_id"]))

        if same_class_ids:
            messages.append(
                f"Peringatan: tumpang tindih dengan label kelas sama (#{', #'.join(map(str, same_class_ids))})."
            )

    buffered_wgs84 = _to_wgs_geom(buffered_utm)
    metrics = {"luas_ha": round(luas_ha, 4), "n_piksel_10m": n_px}
    return True, buffered_wgs84, metrics, messages


def resolve_kecamatan(point_utm, kecamatan_gdf: gpd.GeoDataFrame | None = None) -> str:
    """Tentukan nama kecamatan dari representative_point poligon."""
    if kecamatan_gdf is None and config.KECAMATAN_FILE.exists():
        kecamatan_gdf = gpd.read_file(config.KECAMATAN_FILE)
    if kecamatan_gdf is None or kecamatan_gdf.empty:
        return "Kabupaten Badung"

    kec_utm = kecamatan_gdf.to_crs(epsg=config.TARGET_EPSG)
    hits = kec_utm[kec_utm.geometry.intersects(point_utm)]
    if not hits.empty:
        return str(hits.iloc[0]["kecamatan"])
    return "Perbatasan / Lainnya"


def resolve_blok_cv(point_utm, grid_gdf: gpd.GeoDataFrame | None = None) -> str:
    """Tentukan ID blok CV 2 km x 2 km dari grid_blok_cv.geojson atau koordinat UTM."""
    if grid_gdf is None and config.GRID_CV_GEOJSON.exists():
        grid_gdf = gpd.read_file(config.GRID_CV_GEOJSON)
    if grid_gdf is not None and not grid_gdf.empty:
        grid_utm = grid_gdf.to_crs(epsg=config.TARGET_EPSG)
        hits = grid_utm[grid_utm.geometry.intersects(point_utm)]
        if not hits.empty and "blok_cv" in hits.columns:
            return str(hits.iloc[0]["blok_cv"])

    # Fallback deterministik berbasis grid 2 km UTM 50S
    gx = int(point_utm.x // config.CV_BLOCK_SIZE_M)
    gy = int(point_utm.y // config.CV_BLOCK_SIZE_M)
    return f"B_{gx}_{gy}"


def next_label_id(gdf: gpd.GeoDataFrame) -> int:
    """ID unik berikutnya."""
    if gdf is None or gdf.empty:
        return 1
    return int(gdf["label_id"].max()) + 1


def enrich_attributes(
    geom_wgs84,
    kelas_id: int,
    label_id: int,
    tahun_ref: int = 2024,
    keyakinan: str = "tinggi",
    sumber: str = "digitasi_manual",
    catatan: str = "",
    kecamatan_gdf: gpd.GeoDataFrame | None = None,
    grid_gdf: gpd.GeoDataFrame | None = None,
) -> dict:
    """Isi otomatis atribut lengkap untuk satu fitur label."""
    geom_utm = _to_utm_geom(geom_wgs84)
    area_m2 = float(geom_utm.area)
    rep_pt = geom_utm.representative_point()

    return {
        "label_id": int(label_id),
        "kelas_id": int(kelas_id),
        "kelas": config.CLASSES[int(kelas_id)]["kelas"],
        "tahun_ref": int(tahun_ref),
        "kecamatan": resolve_kecamatan(rep_pt, kecamatan_gdf=kecamatan_gdf),
        "blok_cv": resolve_blok_cv(rep_pt, grid_gdf=grid_gdf),
        "luas_ha": round(area_m2 / 10000.0, 4),
        "n_piksel_10m": int(round(area_m2 / 100.0)),
        "keyakinan": str(keyakinan),
        "sumber": str(sumber),
        "catatan": str(catatan or "").strip(),
        "dibuat": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "geometry": geom_wgs84,
    }


def add_polygon_label(
    geom_or_geojson,
    kelas_id: int,
    tahun_ref: int = 2024,
    keyakinan: str = "tinggi",
    sumber: str = "digitasi_manual",
    catatan: str = "",
    inward_buffer_m: float = config.DEFAULT_INWARD_BUFFER_M,
    labels_path: Path = config.LABELS_FILE,
    backup_dir: Path | None = config.LABELS_BACKUP_DIR,
    boundary_gdf: gpd.GeoDataFrame | None = None,
    kecamatan_gdf: gpd.GeoDataFrame | None = None,
    grid_gdf: gpd.GeoDataFrame | None = None,
):
    """Validasi, perkaya atribut, tambahkan, dan simpan satu poligon label."""
    geom_wgs84 = shape(geom_or_geojson) if isinstance(geom_or_geojson, dict) else geom_or_geojson
    existing = load_labels(labels_path)

    ok, buffered_wgs84, _, messages = validate_polygon(
        geom_wgs84,
        kelas_id=kelas_id,
        existing_gdf=existing,
        inward_buffer_m=inward_buffer_m,
        boundary_gdf=boundary_gdf,
    )
    if not ok:
        return False, existing, None, messages

    new_id = next_label_id(existing)
    record = enrich_attributes(
        buffered_wgs84,
        kelas_id=kelas_id,
        label_id=new_id,
        tahun_ref=tahun_ref,
        keyakinan=keyakinan,
        sumber=sumber,
        catatan=catatan,
        kecamatan_gdf=kecamatan_gdf,
        grid_gdf=grid_gdf,
    )

    new_row = gpd.GeoDataFrame([record], crs="EPSG:4326")
    updated = new_row if existing.empty else gpd.GeoDataFrame(
        pd.concat([existing, new_row], ignore_index=True), crs="EPSG:4326"
    )
    save_labels(updated, path=labels_path, backup_dir=backup_dir)
    return True, updated, record, messages


def delete_label(
    label_id: int,
    labels_path: Path = config.LABELS_FILE,
    backup_dir: Path | None = config.LABELS_BACKUP_DIR,
) -> tuple[bool, gpd.GeoDataFrame]:
    """Hapus satu label berdasarkan label_id."""
    existing = load_labels(labels_path)
    if existing.empty or int(label_id) not in set(existing["label_id"].tolist()):
        return False, existing

    updated = existing[existing["label_id"] != int(label_id)].reset_index(drop=True)
    save_labels(updated, path=labels_path, backup_dir=backup_dir)
    return True, updated


def undo_last(
    labels_path: Path = config.LABELS_FILE,
    backup_dir: Path | None = config.LABELS_BACKUP_DIR,
) -> tuple[int | None, gpd.GeoDataFrame]:
    """Batalkan (hapus) label terakhir yang disimpan."""
    existing = load_labels(labels_path)
    if existing.empty:
        return None, existing

    last_id = int(existing["label_id"].iloc[-1])
    updated = existing.iloc[:-1].reset_index(drop=True)
    save_labels(updated, path=labels_path, backup_dir=backup_dir)
    return last_id, updated


def import_sawah_geojson(
    sawah_path: Path = config.SAWAH_INITIAL_GEOJSON,
    labels_path: Path = config.LABELS_FILE,
    backup_dir: Path | None = config.LABELS_BACKUP_DIR,
    inward_buffer_m: float = 0.0,
) -> tuple[int, int, list[str]]:
    """
    Impor poligon dari sawah.geojson (sekali jalan, sumber='sawah_geojson') sebagai kelas 1 (Sawah).
    Mengembalikan (jumlah_ditambah, jumlah_dilewati, pesan).
    """
    sawah_path = Path(sawah_path)
    if not sawah_path.exists():
        return 0, 0, [f"Berkas tidak ditemukan: {sawah_path}"]

    existing = load_labels(labels_path)
    if not existing.empty and (existing["sumber"] == "sawah_geojson").any():
        return 0, 0, ["sawah.geojson sudah pernah diimpor sebelumnya."]

    gdf_src = gpd.read_file(sawah_path)
    if gdf_src.crs is None:
        gdf_src = gdf_src.set_crs(epsg=4326)
    elif gdf_src.crs.to_epsg() != 4326:
        gdf_src = gdf_src.to_crs(epsg=4326)

    boundary_gdf = gpd.read_file(config.BOUNDARY_FILE) if config.BOUNDARY_FILE.exists() else None
    kecamatan_gdf = gpd.read_file(config.KECAMATAN_FILE) if config.KECAMATAN_FILE.exists() else None
    grid_gdf = gpd.read_file(config.GRID_CV_GEOJSON) if config.GRID_CV_GEOJSON.exists() else None

    added_rows = []
    skipped = 0
    cur_id = next_label_id(existing)
    working = existing.copy()

    for idx, row in gdf_src.iterrows():
        ok, buf_geom, _, _ = validate_polygon(
            row.geometry,
            kelas_id=1,
            existing_gdf=working,
            inward_buffer_m=inward_buffer_m,
            boundary_gdf=boundary_gdf,
            min_area_ha=config.MIN_AREA_HA,
        )
        if not ok:
            skipped += 1
            continue
        rec = enrich_attributes(
            buf_geom,
            kelas_id=1,
            label_id=cur_id,
            tahun_ref=2024,
            keyakinan="tinggi",
            sumber="sawah_geojson",
            catatan=f"Impor petak #{idx + 1} dari sawah.geojson",
            kecamatan_gdf=kecamatan_gdf,
            grid_gdf=grid_gdf,
        )
        added_rows.append(rec)
        working = gpd.GeoDataFrame(
            pd.concat([working, gpd.GeoDataFrame([rec], crs="EPSG:4326")], ignore_index=True),
            crs="EPSG:4326",
        )
        cur_id += 1

    if added_rows:
        save_labels(working, path=labels_path, backup_dir=backup_dir)

    return len(added_rows), skipped, [f"Berhasil mengimpor {len(added_rows)} poligon ({skipped} dilewati karena < 0,1 Ha atau di luar batas)."]
