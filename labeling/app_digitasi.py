"""
=============================================================================
Alat Digitasi Label Latih Berbasis Streamlit (v3.3 - Tahap 1)
=============================================================================
Menggambar poligon contoh lahan (5 kelas) langsung di atas ESRI World Imagery
dengan panduan Sentinel-2 True/False Color, deteksi v3.2, grid blok CV 2 km,
titik saran stratifikasi, validasi otomatis, dan backup bertanggal.

Jalankan:
    streamlit run labeling/app_digitasi.py --server.port 8503
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config
from labeling import label_store

import folium
from folium.plugins import Draw
import geopandas as gpd
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="Alat Digitasi Label Sawah Badung (v3.3)",
    page_icon="✏️",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------------------------
# DATA STATIC CACHE
# ---------------------------------------------------------------------------
@st.cache_data
def load_static_layers():
    gdf_bound = gpd.read_file(config.BOUNDARY_FILE).to_crs(epsg=4326) if config.BOUNDARY_FILE.exists() else None
    gdf_kec = gpd.read_file(config.KECAMATAN_FILE).to_crs(epsg=4326) if config.KECAMATAN_FILE.exists() else None
    gdf_grid = gpd.read_file(config.GRID_CV_GEOJSON).to_crs(epsg=4326) if config.GRID_CV_GEOJSON.exists() else None
    gdf_saran = gpd.read_file(config.SUGGESTED_POINTS_GEOJSON).to_crs(epsg=4326) if config.SUGGESTED_POINTS_GEOJSON.exists() else None
    guides_meta = {}
    if config.GUIDES_META_JSON.exists():
        with open(config.GUIDES_META_JSON, "r", encoding="utf-8") as f:
            guides_meta = json.load(f)
    return gdf_bound, gdf_kec, gdf_grid, gdf_saran, guides_meta


gdf_bound, gdf_kec, gdf_grid, gdf_saran, guides_meta = load_static_layers()

# State manajemen peta & umpan balik
if "map_center" not in st.session_state:
    st.session_state["map_center"] = [-8.55, 115.17]
if "map_zoom" not in st.session_state:
    st.session_state["map_zoom"] = 12
if "map_key_counter" not in st.session_state:
    st.session_state["map_key_counter"] = 0
if "focus_point" not in st.session_state:
    st.session_state["focus_point"] = None
if "last_feedback" not in st.session_state:
    st.session_state["last_feedback"] = None

gdf_labels = label_store.load_labels()


# ---------------------------------------------------------------------------
# SIDEBAR: KONTROL DIGITASI, LAYER, DAN PROGRES TARGET
# ---------------------------------------------------------------------------
with st.sidebar:
    st.title("✏️ Digitasi Label Latih")
    st.caption("v3.3 Tahap 1 — Hybrid MA + Random Forest")
    st.markdown("---")

    st.subheader("1. Kelas & Atribut Aktif")
    class_options = list(config.CLASSES.keys())
    selected_kelas_id = st.radio(
        "Pilih Kelas Poligon:",
        options=class_options,
        format_func=lambda cid: f"● [{cid}] {config.CLASSES[cid]['kelas']}",
    )
    active_meta = config.CLASSES[selected_kelas_id]
    st.markdown(
        f"<div style='padding:6px 10px;border-left:5px solid {active_meta['warna']};"
        f"background:#1e293b;color:#f8fafc;border-radius:4px;font-size:12px;'>"
        f"<b>Panduan:</b> {active_meta['panduan']}</div>",
        unsafe_allow_html=True,
    )

    col_yr, col_conf = st.columns(2)
    with col_yr:
        tahun_ref = st.selectbox("Tahun Ref:", [2024, 2018], index=0)
    with col_conf:
        keyakinan = st.selectbox("Keyakinan:", ["tinggi", "sedang"], index=0)

    inward_buffer_m = st.select_slider("Buffer ke dalam (m):", options=[0, 10, 20], value=int(config.DEFAULT_INWARD_BUFFER_M))
    catatan_input = st.text_input("Catatan (opsional):", placeholder="mis. baru panen / terasering / bera")

    st.markdown("---")
    st.subheader("2. Navigasi & Layer Panduan")

    if gdf_kec is not None:
        kec_names = ["(Pilih Kecamatan)"] + sorted(gdf_kec["kecamatan"].unique().tolist())
        jump_kec = st.selectbox("Lompat ke Kecamatan:", kec_names)
        if jump_kec != "(Pilih Kecamatan)" and st.button("📍 Zoom ke Kecamatan", use_container_width=True):
            geom = gdf_kec[gdf_kec["kecamatan"] == jump_kec].geometry.iloc[0]
            cent = geom.representative_point()
            st.session_state["map_center"] = [float(cent.y), float(cent.x)]
            st.session_state["map_zoom"] = 14
            st.session_state["focus_point"] = None
            st.rerun()

    show_esri = st.checkbox("ESRI World Imagery (Resolusi Tinggi)", value=True)
    show_s2_layer = st.selectbox(
        "Overlay Citra Sentinel-2 (~20m):",
        ["Tidak ada", "s2_rgb_2024", "s2_falsecolor_2024", "s2_rgb_2018", "s2_falsecolor_2018"],
        format_func=lambda k: {
            "Tidak ada": "Tidak ada",
            "s2_rgb_2024": "S2 True Color Okt 2024",
            "s2_falsecolor_2024": "S2 False Color (NIR-SWIR-Red) 2024",
            "s2_rgb_2018": "S2 True Color Okt 2018",
            "s2_falsecolor_2018": "S2 False Color (NIR-SWIR-Red) 2018",
        }[k],
    )
    show_v32_layer = st.selectbox(
        "Overlay Deteksi v3.2 (Panduan):",
        ["Tidak ada", "v32_sawah_2024", "v32_sawah_2018"],
        format_func=lambda k: {
            "Tidak ada": "Tidak ada",
            "v32_sawah_2024": "Deteksi Sawah v3.2 (2024 - Cyan)",
            "v32_sawah_2018": "Deteksi Sawah v3.2 (2018 - Hijau)",
        }[k],
    )
    show_kec = st.checkbox("Batas 6 Kecamatan", value=True)
    show_grid = st.checkbox("Grid Blok CV (2 km x 2 km)", value=False)
    show_saved = st.checkbox("Poligon Label Tersimpan", value=True)
    show_saran_markers = st.checkbox("Tampilkan Titik Saran", value=False)

    st.markdown("---")
    st.subheader("3. Impor Awal (Opsional)")
    already_imported = (not gdf_labels.empty) and (gdf_labels["sumber"] == "sawah_geojson").any()
    if st.button(
        "🌾 Impor sawah.geojson (37 Petak Awal)",
        disabled=already_imported or (not config.SAWAH_INITIAL_GEOJSON.exists()),
        use_container_width=True,
    ):
        added, skipped, msgs = label_store.import_sawah_geojson(inward_buffer_m=0.0)
        st.session_state["last_feedback"] = ("success" if added > 0 else "info", " ".join(msgs))
        st.session_state["map_key_counter"] += 1
        st.rerun()
    if already_imported:
        st.caption("✅ `sawah.geojson` sudah diimpor.")

    st.markdown("---")
    st.subheader("4. Progres Target per Kelas")
    for cid, meta in config.CLASSES.items():
        cnt = int((gdf_labels["kelas_id"] == cid).sum()) if not gdf_labels.empty else 0
        prog = min(cnt / meta["target_min"], 1.0)
        st.progress(prog, text=f"[{cid}] {meta['kelas']}: {cnt}/{meta['target_min']}")


# ---------------------------------------------------------------------------
# HEADER & UMPAN BALIK
# ---------------------------------------------------------------------------
st.title("✏️ Alat Digitasi Label Latih Lahan Sawah — Kabupaten Badung (v3.3)")
st.caption(
    "Gambar poligon (Polygon / Rectangle) sedikit masuk ke dalam petak lahan di atas ESRI World Imagery, "
    "lalu klik **Simpan Poligon**. Data tersimpan otomatis ke `data/labels/labels_training.geojson` beserta backup."
)

if st.session_state["last_feedback"] is not None:
    level, text = st.session_state["last_feedback"]
    if level == "success":
        st.success(text)
    elif level == "warning":
        st.warning(text)
    elif level == "error":
        st.error(text)
    else:
        st.info(text)


# ---------------------------------------------------------------------------
# FITUR TITIK SARAN (STRATIFIKASI BEDA 2018 vs 2024)
# ---------------------------------------------------------------------------
if gdf_saran is not None and not gdf_saran.empty:
    with st.expander("🎯 Titik Saran (Kandidat Sawah Fase Panen / Bera / Beda 2018 vs 2024)", expanded=False):
        c_s1, c_s2, c_s3 = st.columns([1.2, 2.5, 1])
        with c_s1:
            saran_kec_filter = st.selectbox(
                "Filter Kecamatan Saran:",
                ["Semua"] + sorted(gdf_saran["kecamatan"].unique().tolist()),
            )
        sub_saran = gdf_saran if saran_kec_filter == "Semua" else gdf_saran[gdf_saran["kecamatan"] == saran_kec_filter]
        with c_s2:
            saran_options = sub_saran["saran_id"].tolist()
            selected_saran_id = st.selectbox(
                "Pilih Titik Saran:",
                options=saran_options,
                format_func=lambda sid: (
                    f"#{sid} — {sub_saran[sub_saran['saran_id'] == sid]['kecamatan'].iloc[0]} | "
                    f"{sub_saran[sub_saran['saran_id'] == sid]['alasan'].iloc[0]}"
                ),
            )
        with c_s3:
            st.write("")
            if st.button("🎯 Zoom ke Titik Saran", use_container_width=True):
                row_s = sub_saran[sub_saran["saran_id"] == selected_saran_id].iloc[0]
                st.session_state["map_center"] = [float(row_s["lat"]), float(row_s["lon"])]
                st.session_state["map_zoom"] = 16
                st.session_state["focus_point"] = {
                    "lat": float(row_s["lat"]),
                    "lon": float(row_s["lon"]),
                    "label": f"Saran #{int(row_s['saran_id'])}: {row_s['alasan']}",
                }
                st.rerun()


# ---------------------------------------------------------------------------
# BANGUN PETA FOLIUM + DRAW
# ---------------------------------------------------------------------------
m = folium.Map(
    location=st.session_state["map_center"],
    zoom_start=st.session_state["map_zoom"],
    tiles=None,
    control_scale=True,
    max_zoom=20,
)

folium.TileLayer("OpenStreetMap", name="OpenStreetMap", control=True).add_to(m)

if show_esri:
    folium.TileLayer(
        tiles=config.ESRI_IMAGERY_URL,
        attr="Esri, Maxar, Earthstar Geographics",
        name="ESRI World Imagery",
        max_zoom=19,
        control=True,
    ).add_to(m)

# Overlay PNG Sentinel-2 & deteksi v3.2 dari data/guides/
for layer_key, opacity, label_name in [
    (show_s2_layer, 0.85, f"Panduan {show_s2_layer}"),
    (show_v32_layer, 0.55, f"Panduan {show_v32_layer}"),
]:
    if layer_key != "Tidak ada" and layer_key in guides_meta:
        img_path = config.GUIDES_DIR / guides_meta[layer_key]["file"]
        if img_path.exists():
            folium.raster_layers.ImageOverlay(
                image=str(img_path),
                bounds=guides_meta[layer_key]["bounds"],
                opacity=opacity,
                pixelated=(layer_key.startswith("v32_")),
                name=label_name,
            ).add_to(m)

if show_kec and gdf_kec is not None:
    folium.GeoJson(
        gdf_kec,
        name="Batas Kecamatan",
        style_function=lambda _: {"fillColor": "transparent", "color": "#facc15", "weight": 1.6, "fillOpacity": 0.0},
        tooltip=folium.GeoJsonTooltip(fields=["kecamatan"], aliases=["Kecamatan:"]),
    ).add_to(m)

if show_grid and gdf_grid is not None:
    folium.GeoJson(
        gdf_grid,
        name="Grid Blok CV 2 km",
        style_function=lambda _: {"fillColor": "transparent", "color": "#94a3b8", "weight": 0.8, "dashArray": "4 4"},
        tooltip=folium.GeoJsonTooltip(fields=["blok_cv"], aliases=["Blok CV:"]),
    ).add_to(m)

if show_saved and not gdf_labels.empty:
    folium.GeoJson(
        json.loads(gdf_labels.to_json()),
        name="Label Tersimpan",
        style_function=lambda feat: {
            "fillColor": config.CLASSES.get(int(feat["properties"]["kelas_id"]), {}).get("warna", "#ffffff"),
            "color": "#ffffff",
            "weight": 1.4,
            "fillOpacity": 0.55,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=["label_id", "kelas", "kecamatan", "blok_cv", "luas_ha", "tahun_ref"],
            aliases=["ID:", "Kelas:", "Kecamatan:", "Blok CV:", "Luas (Ha):", "Tahun:"],
        ),
    ).add_to(m)

if show_saran_markers and gdf_saran is not None and not gdf_saran.empty:
    for _, srow in gdf_saran.iterrows():
        folium.CircleMarker(
            location=[float(srow["lat"]), float(srow["lon"])],
            radius=5,
            color="#f43f5e",
            fill=True,
            fill_color="#fda4af",
            fill_opacity=0.85,
            tooltip=f"Saran #{int(srow['saran_id'])} ({srow['kecamatan']}): {srow['alasan']}",
        ).add_to(m)

if st.session_state["focus_point"] is not None:
    fp = st.session_state["focus_point"]
    folium.Marker(
        location=[fp["lat"], fp["lon"]],
        tooltip=fp["label"],
        icon=folium.Icon(color="red", icon="crosshairs", prefix="fa"),
    ).add_to(m)

Draw(
    export=False,
    position="topleft",
    draw_options={
        "polyline": False,
        "circle": False,
        "circlemarker": False,
        "marker": False,
        "polygon": {"allowIntersection": False, "shapeOptions": {"color": active_meta["warna"], "weight": 2}},
        "rectangle": {"shapeOptions": {"color": active_meta["warna"], "weight": 2}},
    },
    edit_options={"edit": True, "remove": True},
).add_to(m)

folium.LayerControl(position="topright").add_to(m)

map_state = st_folium(
    m,
    width=None,
    height=560,
    key=f"digitasi_map_{st.session_state['map_key_counter']}",
    returned_objects=["all_drawings", "last_active_drawing", "center", "zoom"],
)

# ---------------------------------------------------------------------------
# TOMBOL AKSI SIMPAN / UNDO / UNDUH
# ---------------------------------------------------------------------------
drawings = (map_state or {}).get("all_drawings") or []
btn_col1, btn_col2, btn_col3, btn_col4 = st.columns([1.6, 1, 1, 1.4])

with btn_col1:
    save_clicked = st.button(
        f"💾 Simpan Poligon ({len(drawings)} gambar aktif -> [{selected_kelas_id}] {active_meta['kelas']})",
        type="primary",
        disabled=(len(drawings) == 0),
        use_container_width=True,
    )

with btn_col2:
    undo_clicked = st.button("↩️ Undo Terakhir", disabled=gdf_labels.empty, use_container_width=True)

with btn_col3:
    clear_clicked = st.button("🧹 Bersihkan Kanvas", disabled=(len(drawings) == 0), use_container_width=True)

with btn_col4:
    if config.LABELS_FILE.exists():
        with open(config.LABELS_FILE, "r", encoding="utf-8") as f:
            st.download_button(
                "📥 Unduh labels_training.geojson",
                data=f.read(),
                file_name="labels_training.geojson",
                mime="application/geo+json",
                use_container_width=True,
            )

if save_clicked and drawings:
    # Pertahankan posisi tampilan peta saat menyimpan
    if map_state and map_state.get("center"):
        st.session_state["map_center"] = [map_state["center"]["lat"], map_state["center"]["lng"]]
    if map_state and map_state.get("zoom"):
        st.session_state["map_zoom"] = int(map_state["zoom"])

    saved_count = 0
    warn_msgs = []
    err_msgs = []
    for feat in drawings:
        geom_dict = feat.get("geometry")
        if not geom_dict:
            continue
        ok, _, rec, msgs = label_store.add_polygon_label(
            geom_dict,
            kelas_id=selected_kelas_id,
            tahun_ref=tahun_ref,
            keyakinan=keyakinan,
            sumber="digitasi_manual",
            catatan=catatan_input,
            inward_buffer_m=float(inward_buffer_m),
            boundary_gdf=gdf_bound,
            kecamatan_gdf=gdf_kec,
            grid_gdf=gdf_grid,
        )
        if ok:
            saved_count += 1
            warn_msgs.extend(msgs)
        else:
            err_msgs.extend(msgs)

    if saved_count > 0 and not err_msgs:
        summary = f"Berhasil menyimpan {saved_count} poligon [{active_meta['kelas']}]."
        if warn_msgs:
            summary += " " + " ".join(warn_msgs)
        st.session_state["last_feedback"] = ("warning" if warn_msgs else "success", summary)
        st.session_state["map_key_counter"] += 1
    elif saved_count > 0 and err_msgs:
        st.session_state["last_feedback"] = (
            "warning",
            f"Tersimpan {saved_count} poligon, namun ada yang ditolak: {' | '.join(err_msgs)}",
        )
        st.session_state["map_key_counter"] += 1
    else:
        st.session_state["last_feedback"] = ("error", f"Poligon ditolak: {' | '.join(err_msgs)}")
    st.rerun()

if undo_clicked:
    undone_id, _ = label_store.undo_last()
    if undone_id is not None:
        st.session_state["last_feedback"] = ("info", f"Label #{undone_id} berhasil dibatalkan (Undo).")
        st.session_state["map_key_counter"] += 1
        st.rerun()

if clear_clicked:
    st.session_state["map_key_counter"] += 1
    st.rerun()


# ---------------------------------------------------------------------------
# PANEL BAWAH: MATRIKS SEBARAN, TABEL LABEL & PANDUAN
# ---------------------------------------------------------------------------
st.markdown("---")
tab_tbl, tab_mat, tab_guide = st.tabs([
    f"📋 Tabel Label Tersimpan ({len(gdf_labels)})",
    "📊 Matriks Sebaran (Kelas × Kecamatan)",
    "📖 Panduan Digitasi",
])

with tab_tbl:
    if gdf_labels.empty:
        st.info("Belum ada label tersimpan. Gambar poligon di peta lalu klik **Simpan Poligon**, atau impor `sawah.geojson` di sidebar.")
    else:
        fc1, fc2 = st.columns(2)
        with fc1:
            flt_kelas = st.multiselect(
                "Filter Kelas:",
                options=sorted(gdf_labels["kelas"].unique().tolist()),
                default=sorted(gdf_labels["kelas"].unique().tolist()),
            )
        with fc2:
            flt_kec = st.multiselect(
                "Filter Kecamatan:",
                options=sorted(gdf_labels["kecamatan"].unique().tolist()),
                default=sorted(gdf_labels["kecamatan"].unique().tolist()),
            )

        df_view = gdf_labels[gdf_labels["kelas"].isin(flt_kelas) & gdf_labels["kecamatan"].isin(flt_kec)].drop(columns=["geometry"])
        st.dataframe(df_view, use_container_width=True, hide_index=True)

        del_c1, del_c2 = st.columns([2, 1])
        with del_c1:
            del_id = st.selectbox("Pilih ID Label untuk Dihapus:", options=df_view["label_id"].tolist())
        with del_c2:
            st.write("")
            if st.button("🗑️ Hapus Label Terpilih", use_container_width=True):
                ok_del, _ = label_store.delete_label(int(del_id))
                if ok_del:
                    st.session_state["last_feedback"] = ("info", f"Label #{del_id} berhasil dihapus.")
                    st.session_state["map_key_counter"] += 1
                    st.rerun()

with tab_mat:
    kec_list = sorted(gdf_kec["kecamatan"].unique().tolist()) if gdf_kec is not None else []
    class_names = [meta["kelas"] for meta in config.CLASSES.values()]
    mat = pd.DataFrame(0, index=class_names, columns=kec_list)
    if not gdf_labels.empty:
        ct = pd.crosstab(gdf_labels["kelas"], gdf_labels["kecamatan"])
        for r in ct.index:
            for c in ct.columns:
                if r in mat.index and c in mat.columns:
                    mat.loc[r, c] = int(ct.loc[r, c])
    mat["Total"] = mat.sum(axis=1)

    def highlight_zero(val):
        return "background-color: #7f1d1d; color: #fecaca;" if val == 0 else ""

    st.dataframe(mat.style.map(highlight_zero, subset=kec_list), use_container_width=True)
    st.caption("Sel berwarna merah menandakan kombinasi Kelas × Kecamatan masih 0 poligon (prioritaskan agar spatial CV seimbang).")

with tab_guide:
    st.markdown(
        """
        ### Panduan Praktis Digitasi Label Latih (v3.3)
        1. **Tandai penggunaan lahan, bukan hanya warna sesaat:** Sebidang sawah dengan pola petak & pematang tetap diberi label **[1] Sawah (semua fase)** walaupun di citra ESRI sedang tergenang, hijau, menguning, baru dipanen (cokelat/jerami), atau bera (mengering).
        2. **Prioritaskan fase sulit:** Gunakan panel **Titik Saran** untuk melompat ke area yang deteksi v3.2 2018 & 2024-nya berbeda, lalu aktifkan overlay **S2 False Color (NIR-SWIR-Red)** untuk membantu membedakan sawah panen/bera vs tanah urukan konstruksi.
        3. **Gambar sedikit masuk ke dalam petak:** Secara default alat menerapkan *inward buffer* **10 m** agar tepi piksel Sentinel-2 (10 m) tidak tercampur jalan atau pematang besar.
        4. **Sebar di seluruh 6 kecamatan:** Usahakan tiap kelas memiliki contoh di minimal **4–6 kecamatan** agar validasi *spatial cross-validation* (`blok_cv` 2 km) jujur dan stabil.
        5. **Jalankan QC setelah selesai:** Jalankan `python scripts/01_label_qc.py` untuk memeriksa status kesiapan sebelum masuk Tahap 2 (Random Forest + Sentinel-1/2).
        """
    )
