"""
Unit Test Otomatis untuk labeling/label_store.py
================================================
Memverifikasi seluruh aturan validasi Bagian 7 Rancangan v3.3 Tahap 1:
  1. Poligon di luar Kabupaten Badung ditolak
  2. Poligon < 0,1 Ha setelah buffer ke dalam ditolak
  3. Tumpang tindih dengan kelas berbeda ditolak (kelas sama diperingatkan namun lolos)
  4. Simpan -> muat ulang identik + berkas backup terbentuk
  5. Atribut kecamatan & blok_cv terisi benar untuk koordinat uji di Badung
"""

import sys
import tempfile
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
from shapely.geometry import box


def make_square_wgs84(lon: float, lat: float, half_size_m: float):
    """Buat bujur sangkar di sekitar (lon, lat) dengan ukuran 2*half_size_m meter."""
    pt_utm = gpd.GeoSeries(
        [gpd.points_from_xy([lon], [lat])[0]], crs="EPSG:4326"
    ).to_crs(epsg=config.TARGET_EPSG).iloc[0]
    sq_utm = box(
        pt_utm.x - half_size_m,
        pt_utm.y - half_size_m,
        pt_utm.x + half_size_m,
        pt_utm.y + half_size_m,
    )
    return gpd.GeoSeries([sq_utm], crs=f"EPSG:{config.TARGET_EPSG}").to_crs(epsg=4326).iloc[0]


def run_tests():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        labels_path = tmp / "labels_training.geojson"
        backup_dir = tmp / "backup"

        # Titik uji yang pasti berada di dalam Kecamatan Mengwi, Kab. Badung
        mengwi_lon, mengwi_lat = 115.174, -8.545
        # Titik uji yang pasti berada di luar Kab. Badung (laut selatan jauh)
        outside_lon, outside_lat = 115.000, -9.100

        # 1. Poligon di luar Badung harus ditolak
        poly_out = make_square_wgs84(outside_lon, outside_lat, half_size_m=60)
        ok, _, _, msgs = label_store.add_polygon_label(
            poly_out, kelas_id=1, labels_path=labels_path, backup_dir=backup_dir
        )
        assert not ok, "Poligon di luar Badung seharusnya ditolak!"
        assert any("luar batas" in m.lower() for m in msgs), f"Pesan salah: {msgs}"
        print("[PASS 1] Poligon di luar Badung ditolak.")

        # 2. Poligon terlalu kecil (< 0.1 Ha setelah buffer 10m -> misal 40x40m jadi 20x20m = 0.04 Ha) ditolak
        poly_small = make_square_wgs84(mengwi_lon, mengwi_lat, half_size_m=20)
        ok, _, _, msgs = label_store.add_polygon_label(
            poly_small, kelas_id=1, inward_buffer_m=10.0, labels_path=labels_path, backup_dir=backup_dir
        )
        assert not ok, "Poligon < 0.1 Ha setelah buffer seharusnya ditolak!"
        assert any("kurang dari batas minimum" in m.lower() for m in msgs), f"Pesan salah: {msgs}"
        print("[PASS 2] Poligon < 0,1 Ha setelah buffer ke dalam ditolak.")

        # 3. Poligon valid di Mengwi (120x120m -> setelah buffer 10m jadi 100x100m = 1.0 Ha) harus lolos
        poly_valid = make_square_wgs84(mengwi_lon, mengwi_lat, half_size_m=60)
        ok, gdf1, rec1, msgs = label_store.add_polygon_label(
            poly_valid,
            kelas_id=1,
            tahun_ref=2024,
            keyakinan="tinggi",
            catatan="uji mengwi",
            inward_buffer_m=10.0,
            labels_path=labels_path,
            backup_dir=backup_dir,
        )
        assert ok, f"Poligon valid seharusnya lolos, gagal: {msgs}"
        assert rec1["kecamatan"] == "Mengwi", f"Kecamatan tidak cocok: {rec1['kecamatan']}"
        assert rec1["blok_cv"].startswith("B_"), f"Format blok_cv salah: {rec1['blok_cv']}"
        assert 0.95 <= rec1["luas_ha"] <= 1.05, f"Luas setelah buffer harus ~1.0 Ha, dapat {rec1['luas_ha']}"
        print(f"[PASS 3] Poligon valid tersimpan | kecamatan={rec1['kecamatan']}, blok_cv={rec1['blok_cv']}, luas={rec1['luas_ha']} Ha.")

        # 4. Tumpang tindih beda kelas harus ditolak
        poly_overlap = make_square_wgs84(mengwi_lon + 0.0002, mengwi_lat, half_size_m=60)
        ok, _, _, msgs = label_store.add_polygon_label(
            poly_overlap, kelas_id=3, inward_buffer_m=10.0, labels_path=labels_path, backup_dir=backup_dir
        )
        assert not ok, "Tumpang tindih beda kelas seharusnya ditolak!"
        assert any("tumpang tindih" in m.lower() for m in msgs), f"Pesan salah: {msgs}"
        print("[PASS 4] Tumpang tindih beda kelas ditolak.")

        # 5. Tumpang tindih kelas sama diperbolehkan dengan pesan peringatan
        ok, gdf2, rec2, msgs = label_store.add_polygon_label(
            poly_overlap, kelas_id=1, inward_buffer_m=10.0, labels_path=labels_path, backup_dir=backup_dir
        )
        assert ok, f"Tumpang tindih kelas sama seharusnya lolos: {msgs}"
        assert any("peringatan" in m.lower() for m in msgs), f"Seharusnya ada pesan peringatan: {msgs}"
        print("[PASS 5] Tumpang tindih kelas sama lolos dengan peringatan.")

        # 6. Simpan -> muat ulang identik + JSON serializable untuk Folium + backup terbentuk
        import json
        reloaded = label_store.load_labels(labels_path)
        assert len(reloaded) == len(gdf2) == 2
        assert list(reloaded["label_id"]) == [1, 2]
        assert list(reloaded["kelas_id"]) == [1, 1]
        json.dumps(reloaded.__geo_interface__)
        backups = list(backup_dir.glob("labels_training_*.geojson"))
        assert len(backups) >= 2, f"Backup tidak terbentuk: {backups}"
        print(f"[PASS 6] Reload identik ({len(reloaded)} baris), JSON-serializable & {len(backups)} file backup terbentuk.")

        # 7. Undo & delete
        undone_id, gdf_after_undo = label_store.undo_last(labels_path=labels_path, backup_dir=backup_dir)
        assert undone_id == 2 and len(gdf_after_undo) == 1
        deleted, gdf_after_del = label_store.delete_label(1, labels_path=labels_path, backup_dir=backup_dir)
        assert deleted and len(gdf_after_del) == 0
        print("[PASS 7] Undo & delete bekerja dengan benar.")

    print("\nSEMUA UNIT TEST LABEL_STORE LULUS!")


if __name__ == "__main__":
    run_tests()
