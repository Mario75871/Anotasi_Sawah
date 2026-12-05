"""
Script 00: Persiapan Overlay Panduan Visual, Grid Blok CV 2 km & Titik Saran
============================================================================
Menghasilkan aset ringan di data/guides/ untuk mempercepat rendering peta
digitasi di Streamlit:
  - s2_rgb_2018.png, s2_rgb_2024.png (True Color B04-B03-B02, ~20m, EPSG:4326)
  - s2_falsecolor_2018.png, s2_falsecolor_2024.png (B08-B11-B04, ~20m, EPSG:4326)
  - v32_sawah_2018.png, v32_sawah_2024.png (Overlay transparan deteksi v3.2)
  - guides_metadata.json (koordinat bounds WGS84 setiap overlay PNG)
  - grid_blok_cv.geojson (grid 2 km x 2 km dalam batas Kabupaten Badung)
  - titik_saran.geojson (titik kandidat perbedaan 2018 vs 2024 per kecamatan)
"""

import json
import math
import sys
from pathlib import Path

if sys.stdout.encoding != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config

import geopandas as gpd
import numpy as np
from PIL import Image
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, calculate_default_transform, reproject
from shapely.geometry import Point, box

DISPLAY_RES_DEG = 0.00018  # +/- 20 m untuk tampilan overlay ringan di browser


def resolve_band_indices(descriptions):
    """Peta nama band ke nomor band 1-based rasterio."""
    default = {"B02": 1, "B03": 2, "B04": 3, "B08": 4, "B11": 5}
    if not descriptions:
        return default
    upper = [d.upper() if d else "" for d in descriptions]
    out = default.copy()
    for name in default:
        if name in upper:
            out[name] = upper.index(name) + 1
    return out


def stretch_channel(arr, valid_mask):
    """Stretch persentil 2-98 ke uint8 [0, 255]."""
    vals = arr[valid_mask & np.isfinite(arr) & (arr > 0)]
    if vals.size == 0:
        return np.zeros(arr.shape, dtype=np.uint8)
    p2, p98 = np.percentile(vals, (2, 98))
    if p98 <= p2:
        p98 = p2 + 1e-6
    scaled = np.clip((arr - p2) / (p98 - p2), 0.0, 1.0)
    return (scaled * 255.0).astype(np.uint8)


def export_s2_guides(composite_path: Path, year: int, gdf_bound_wgs: gpd.GeoDataFrame, meta_out: dict):
    """Ekspor PNG True Color (B04,B03,B02) dan False Color (B08,B11,B04) dalam EPSG:4326."""
    if not composite_path.exists():
        print(f"  [SKIP] Komposit {year} tidak ditemukan: {composite_path}")
        return

    with rasterio.open(composite_path) as src:
        bmap = resolve_band_indices(src.descriptions)
        dst_crs = "EPSG:4326"
        minx, miny, maxx, maxy = gdf_bound_wgs.total_bounds
        width = max(1, int(math.ceil((maxx - minx) / DISPLAY_RES_DEG)))
        height = max(1, int(math.ceil((maxy - miny) / DISPLAY_RES_DEG)))
        dst_transform = rasterio.transform.from_bounds(minx, miny, maxx, maxy, width, height)

        bands_data = {}
        for bname in ("B02", "B03", "B04", "B08", "B11"):
            dst_arr = np.full((height, width), np.nan, dtype=np.float32)
            reproject(
                source=rasterio.band(src, bmap[bname]),
                destination=dst_arr,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
            bands_data[bname] = dst_arr

    inside = geometry_mask(gdf_bound_wgs.geometry.values, out_shape=(height, width), transform=dst_transform, invert=True)
    bounds = [[float(miny), float(minx)], [float(maxy), float(maxx)]]

    for key_prefix, ch_names in [
        ("s2_rgb", ("B04", "B03", "B02")),
        ("s2_falsecolor", ("B08", "B11", "B04")),
    ]:
        key = f"{key_prefix}_{year}"
        valid = inside & np.isfinite(bands_data[ch_names[0]]) & (bands_data[ch_names[0]] > 0)
        rgba = np.zeros((height, width, 4), dtype=np.uint8)
        for i, bn in enumerate(ch_names):
            rgba[:, :, i] = stretch_channel(bands_data[bn], valid)
        rgba[valid, 3] = 255
        out_png = config.GUIDE_FILES[key]
        out_png.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(rgba, mode="RGBA").save(out_png, optimize=True)
        meta_out[key] = {"file": out_png.name, "bounds": bounds}
        print(f"  [OK] {out_png.name} ({out_png.stat().st_size / 1e3:.1f} KB)")


def export_v32_mask_guide(tif_path: Path, key: str, rgb_hex: str, meta_out: dict):
    """Ekspor raster biner v3.2 sebagai PNG transparan EPSG:4326."""
    if not tif_path.exists():
        print(f"  [SKIP] Raster v3.2 tidak ditemukan: {tif_path}")
        return

    r_col, g_col, b_col = int(rgb_hex[1:3], 16), int(rgb_hex[3:5], 16), int(rgb_hex[5:7], 16)
    with rasterio.open(tif_path) as src:
        dst_crs = "EPSG:4326"
        transform, width, height = calculate_default_transform(
            src.crs, dst_crs, src.width, src.height, *src.bounds, resolution=DISPLAY_RES_DEG
        )
        dst_arr = np.zeros((height, width), dtype=np.uint8)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst_arr,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=0,
            dst_transform=transform,
            dst_crs=dst_crs,
            dst_nodata=0,
            resampling=Resampling.nearest,
        )
        west, south, east, north = rasterio.transform.array_bounds(height, width, transform)

    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    mask = dst_arr == 1
    rgba[mask, 0] = r_col
    rgba[mask, 1] = g_col
    rgba[mask, 2] = b_col
    rgba[mask, 3] = 185

    out_png = config.GUIDE_FILES[key]
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(out_png, optimize=True)
    meta_out[key] = {"file": out_png.name, "bounds": [[float(south), float(west)], [float(north), float(east)]]}
    print(f"  [OK] {out_png.name} ({out_png.stat().st_size / 1e3:.1f} KB)")


def build_cv_grid(gdf_bound_wgs: gpd.GeoDataFrame):
    """Buat grid blok spatial CV 2 km x 2 km di UTM 50S dan simpan dalam WGS84."""
    bound_utm = gdf_bound_wgs.to_crs(epsg=config.TARGET_EPSG)
    bound_union = bound_utm.union_all()
    minx, miny, maxx, maxy = bound_utm.total_bounds
    step = config.CV_BLOCK_SIZE_M

    gx0 = int(math.floor(minx / step))
    gx1 = int(math.floor(maxx / step))
    gy0 = int(math.floor(miny / step))
    gy1 = int(math.floor(maxy / step))

    cells = []
    for gx in range(gx0, gx1 + 1):
        for gy in range(gy0, gy1 + 1):
            cell = box(gx * step, gy * step, (gx + 1) * step, (gy + 1) * step)
            if cell.intersects(bound_union):
                cells.append({"blok_cv": f"B_{gx}_{gy}", "geometry": cell})

    gdf_grid = gpd.GeoDataFrame(cells, crs=f"EPSG:{config.TARGET_EPSG}").to_crs(epsg=4326)
    config.GRID_CV_GEOJSON.parent.mkdir(parents=True, exist_ok=True)
    gdf_grid.to_file(config.GRID_CV_GEOJSON, driver="GeoJSON")
    print(f"  [OK] {config.GRID_CV_GEOJSON.name}: {len(gdf_grid)} blok CV (2 km x 2 km)")


def build_suggested_points(gdf_kec_wgs: gpd.GeoDataFrame, per_kec: int = 10):
    """
    Bangkitkan Titik Saran per kecamatan, diprioritaskan pada area perbedaan deteksi
    v3.2 2018 vs 2024 (kandidat sawah fase panen/bera/menguning atau alih fungsi).
    """
    if not config.V32_SAWAH_2018_TIF.exists() or not config.V32_SAWAH_2024_TIF.exists():
        print("  [SKIP] Raster v3.2 belum lengkap untuk membuat titik saran.")
        return

    with rasterio.open(config.V32_SAWAH_2018_TIF) as s18:
        arr18 = s18.read(1)
        transform = s18.transform
        crs = s18.crs
    with rasterio.open(config.V32_SAWAH_2024_TIF) as s24:
        arr24 = s24.read(1)

    if arr18.shape != arr24.shape:
        print("  [SKIP] Dimensi sawah_2018.tif dan sawah_2024.tif berbeda.")
        return

    diff_18_only = (arr18 == 1) & (arr24 == 0)
    diff_24_only = (arr18 == 0) & (arr24 == 1)
    both_paddy = (arr18 == 1) & (arr24 == 1)

    gdf_kec_utm = gdf_kec_wgs.to_crs(crs)
    rng = np.random.default_rng(seed=2024)
    records = []
    pt_id = 1

    for _, krow in gdf_kec_utm.iterrows():
        kec_name = str(krow["kecamatan"])
        kmask = geometry_mask([krow.geometry], out_shape=arr18.shape, transform=transform, invert=True)

        # Prioritaskan 6 titik beda 2018->2024, 2 titik beda 2024->2018, 2 titik konsisten sawah
        quotas = [
            ("Sawah 2018 saja (kandidat panen/bera/konversi)", diff_18_only & kmask, 6),
            ("Sawah 2024 saja (kandidat beda fase tanam)", diff_24_only & kmask, 2),
            ("Sawah konsisten 2018 & 2024", both_paddy & kmask, 2),
        ]
        for alasan, cand_mask, quota in quotas:
            rs, cs = np.where(cand_mask)
            if rs.size == 0:
                continue
            take = min(quota, rs.size)
            picks = rng.choice(rs.size, size=take, replace=False)
            for idx in picks:
                x, y = rasterio.transform.xy(transform, int(rs[idx]), int(cs[idx]))
                records.append({
                    "saran_id": pt_id,
                    "kecamatan": kec_name,
                    "alasan": alasan,
                    "geometry": Point(x, y),
                })
                pt_id += 1

    if records:
        gdf_pts = gpd.GeoDataFrame(records, crs=crs).to_crs(epsg=4326)
        gdf_pts["lon"] = gdf_pts.geometry.x.round(6)
        gdf_pts["lat"] = gdf_pts.geometry.y.round(6)
        gdf_pts.to_file(config.SUGGESTED_POINTS_GEOJSON, driver="GeoJSON")
        print(f"  [OK] {config.SUGGESTED_POINTS_GEOJSON.name}: {len(gdf_pts)} titik saran lintas 6 kecamatan")


def main():
    print("=" * 72)
    print("Script 00: Persiapan Overlay Panduan, Grid Blok CV & Titik Saran (v3.3)")
    print("=" * 72)

    gdf_bound = gpd.read_file(config.BOUNDARY_FILE).to_crs(epsg=4326)
    gdf_kec = gpd.read_file(config.KECAMATAN_FILE).to_crs(epsg=4326)
    guides_meta = {}

    print("\n--- TAHAP 1: Overlay Sentinel-2 True Color & False Color (~20m) ---")
    export_s2_guides(config.V32_COMPOSITE_2018, 2018, gdf_bound, guides_meta)
    export_s2_guides(config.V32_COMPOSITE_2024, 2024, gdf_bound, guides_meta)

    print("\n--- TAHAP 2: Overlay Deteksi Sawah v3.2 ---")
    export_v32_mask_guide(config.V32_SAWAH_2018_TIF, "v32_sawah_2018", "#2ecc71", guides_meta)
    export_v32_mask_guide(config.V32_SAWAH_2024_TIF, "v32_sawah_2024", "#00bcd4", guides_meta)

    config.GUIDES_META_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(config.GUIDES_META_JSON, "w", encoding="utf-8") as f:
        json.dump(guides_meta, f, indent=2)
    print(f"  [OK] Metadata overlay disimpan: {config.GUIDES_META_JSON.name}")

    print("\n--- TAHAP 3: Grid Blok Spatial CV (2 km x 2 km) ---")
    build_cv_grid(gdf_bound)

    print("\n--- TAHAP 4: Titik Saran Stratifikasi (Beda 2018 vs 2024) ---")
    build_suggested_points(gdf_kec)

    print("\n[SELESAI] Script 00 selesai!")


if __name__ == "__main__":
    main()
