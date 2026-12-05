"""
Script 01: Quality Control (QC) & Laporan Sebaran Label Latih (v3.3)
====================================================================
Menganalisis data/labels/labels_training.geojson dan menghasilkan:
  - output/labels/label_qc_summary.csv (ringkasan per kelas & sebaran kecamatan/blok_cv)
  - output/labels/peta_sebaran_label.png (peta sebaran poligon label di Kab. Badung)
  - Pemeriksaan kualitas: tumpang tindih, poligon < 0.1 Ha, blok CV 1 kelas, status siap latih
"""

import sys
from pathlib import Path

if sys.stdout.encoding != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
from labeling import label_store

import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import pandas as pd


def run_qc(labels_path: Path = config.LABELS_FILE):
    print("=" * 72)
    print("Script 01: Quality Control & Laporan Sebaran Label Latih (v3.3)")
    print("=" * 72)

    gdf = label_store.load_labels(labels_path)
    print(f"  Berkas label: {labels_path} ({len(gdf)} poligon)")

    rows = []
    ready_all = True
    for cid, meta in config.CLASSES.items():
        sub = gdf[gdf["kelas_id"] == cid] if not gdf.empty else gdf
        n_poly = len(sub)
        total_ha = float(sub["luas_ha"].sum()) if n_poly > 0 else 0.0
        total_px = int(sub["n_piksel_10m"].sum()) if n_poly > 0 else 0
        n_kec = int(sub["kecamatan"].nunique()) if n_poly > 0 else 0
        n_blok = int(sub["blok_cv"].nunique()) if n_poly > 0 else 0

        meets_count = n_poly >= meta["target_min"]
        meets_spread = n_kec >= config.MIN_KECAMATAN_SPREAD
        status = "OK" if (meets_count and meets_spread) else "KURANG"
        if status != "OK":
            ready_all = False

        rows.append({
            "kelas_id": cid,
            "kelas": meta["kelas"],
            "jumlah_poligon": n_poly,
            "target_min": meta["target_min"],
            "luas_ha": round(total_ha, 3),
            "n_piksel_10m": total_px,
            "jumlah_kecamatan": n_kec,
            "jumlah_blok_cv": n_blok,
            "status": status,
        })

    df_summary = pd.DataFrame(rows)
    config.OUTPUT_LABELS_DIR.mkdir(parents=True, exist_ok=True)
    df_summary.to_csv(config.LABEL_QC_CSV, index=False)

    print("\n--- RINGKASAN PER KELAS ---")
    print(df_summary.to_string(index=False))

    # Pemeriksaan kualitas tambahan
    print("\n--- PEMERIKSAAN KUALITAS ---")
    small_count = 0
    cross_overlaps = 0
    single_class_blocks = 0

    if not gdf.empty:
        small_count = int((gdf["luas_ha"] < config.MIN_AREA_HA).sum())
        gdf_utm = gdf.to_crs(epsg=config.TARGET_EPSG)
        for i in range(len(gdf_utm)):
            for j in range(i + 1, len(gdf_utm)):
                if int(gdf_utm.iloc[i]["kelas_id"]) == int(gdf_utm.iloc[j]["kelas_id"]):
                    continue
                if gdf_utm.iloc[i].geometry.intersection(gdf_utm.iloc[j].geometry).area > 1.0:
                    cross_overlaps += 1

        blk_classes = gdf.groupby("blok_cv")["kelas_id"].nunique()
        single_class_blocks = int((blk_classes == 1).sum())

        print(f"  Matriks Kelas x Kecamatan:")
        piv = pd.crosstab(gdf["kelas"], gdf["kecamatan"], margins=True)
        print(piv.to_string())

    print(f"\n  Poligon < {config.MIN_AREA_HA} Ha        : {small_count}")
    print(f"  Tumpang tindih beda kelas : {cross_overlaps}")
    print(f"  Blok CV hanya 1 kelas     : {single_class_blocks}")

    if cross_overlaps > 0 or small_count > 0:
        ready_all = False

    print("\n" + "=" * 72)
    print(f"  STATUS KESIAPAN LATIH: {'SIAP LATIH (Tahap 2)' if ready_all else 'BELUM SIAP LATIH (Lanjutkan Digitasi)'}")
    print("=" * 72)

    # Buat peta sebaran label
    plot_label_map(gdf, config.LABEL_MAP_PNG)
    print(f"  [OK] CSV QC disimpan : {config.LABEL_QC_CSV}")
    print(f"  [OK] Peta sebaran    : {config.LABEL_MAP_PNG}")


def plot_label_map(gdf_labels: gpd.GeoDataFrame, out_png: Path):
    """Plot sebaran spasial poligon label di atas batas kecamatan & grid blok CV."""
    fig, ax = plt.subplots(figsize=(9, 11))

    if config.KECAMATAN_FILE.exists():
        gdf_kec = gpd.read_file(config.KECAMATAN_FILE).to_crs(epsg=4326)
        gdf_kec.plot(ax=ax, facecolor="#f8fafc", edgecolor="#64748b", linewidth=1.0)
        for _, row in gdf_kec.iterrows():
            pt = row.geometry.representative_point()
            ax.annotate(row["kecamatan"], xy=(pt.x, pt.y), ha="center", va="center", fontsize=8, color="#334155")

    if config.GRID_CV_GEOJSON.exists():
        gdf_grid = gpd.read_file(config.GRID_CV_GEOJSON).to_crs(epsg=4326)
        gdf_grid.boundary.plot(ax=ax, color="#cbd5e1", linewidth=0.5, linestyle="--")

    legend_handles = []
    for cid, meta in config.CLASSES.items():
        legend_handles.append(Patch(facecolor=meta["warna"], edgecolor="black", label=f"{cid}: {meta['kelas']}"))
        if not gdf_labels.empty:
            sub = gdf_labels[gdf_labels["kelas_id"] == cid]
            if not sub.empty:
                sub.plot(ax=ax, facecolor=meta["warna"], edgecolor="black", linewidth=0.6, alpha=0.85)
                # Tandai centroid agar poligon kecil tetap terlihat di skala kabupaten
                pts = sub.geometry.representative_point()
                ax.scatter(pts.x, pts.y, s=26, color=meta["warna"], edgecolor="black", linewidth=0.5, zorder=5)

    ax.set_title(f"Sebaran Label Latih Kabupaten Badung ({len(gdf_labels)} Poligon)", fontsize=12, fontweight="bold")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.legend(handles=legend_handles, loc="lower left", fontsize=8.5, framealpha=0.92)
    plt.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=180, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    run_qc()
