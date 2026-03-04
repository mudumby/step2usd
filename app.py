"""step2usd — Web UI for STEP → USD conversion."""

import os
import sys
import tempfile
import time

import streamlit as st

# Setup FreeCAD before importing step2usd modules
from step2usd.freecad_finder import setup_freecad
setup_freecad()

from step2usd.tessellator import (
    import_step, tessellate_objects, tessellate_objects_with_face_colors)
from step2usd.usd_writer import write_mesh, write_scene
from step2usd.coord import CoordTransform

st.set_page_config(page_title="step2usd", page_icon="🔧", layout="centered")

st.title("step2usd")
st.caption("Convert STEP CAD files to USD (Universal Scene Description)")

# ─── File upload ──────────────────────────────────────────────
uploaded = st.file_uploader(
    "Drop a STEP file here",
    type=["step", "stp"],
    help="Accepts .step and .stp files of any size",
)

if not uploaded:
    st.info("Upload a STEP file to get started.")
    st.stop()

# ─── Settings ────────────────────────────────────────────────
with st.expander("Conversion Settings", expanded=False):
    col1, col2 = st.columns(2)

    with col1:
        output_format = st.selectbox("Output format", ["USDC (binary)", "USDA (text)"])
        linear_defl = st.slider(
            "Tessellation quality",
            min_value=0.05, max_value=2.0, value=0.5, step=0.05,
            help="Linear deflection (mm). Lower = finer mesh, larger file.")

    with col2:
        split_mode = st.selectbox("Grouping", ["Single mesh", "Per solid"])
        color_mode = st.selectbox(
            "Color",
            ["Auto (from STEP file)", "Custom color", "No color"],
            help="Auto extracts original colors from the STEP file.")

    if color_mode == "Custom color":
        color_hex = st.color_picker("Display color", "#999CA6")
    else:
        color_hex = None

    col3, col4 = st.columns(2)
    with col3:
        input_up = st.selectbox("Input up axis", ["Z (default)", "Y"])
        input_unit = st.selectbox("Input units", ["mm (default)", "cm", "m", "in"])
    with col4:
        output_up = st.selectbox("Output up axis", ["Y (USD default)", "Z"])
        output_unit = st.selectbox("Output units", ["cm (USD default)", "mm", "m", "in"])

# Parse settings
ext = ".usdc" if "USDC" in output_format else ".usda"
split = "solid" if "Per solid" in split_mode else "none"
in_up = "z" if "Z" in input_up else "y"
out_up = "y" if "Y" in output_up else "z"
in_unit = input_unit.split()[0]
out_unit = output_unit.split()[0]

# Parse manual color
manual_color = None
if color_hex:
    r = int(color_hex[1:3], 16) / 255
    g = int(color_hex[3:5], 16) / 255
    b = int(color_hex[5:7], 16) / 255
    manual_color = (r, g, b)

# ─── Convert ─────────────────────────────────────────────────
base_name = os.path.splitext(uploaded.name)[0]
safe_name = "".join(c if c.isalnum() or c == "_" else "_" for c in base_name)
if safe_name and not (safe_name[0].isalpha() or safe_name[0] == "_"):
    safe_name = "_" + safe_name
output_name = base_name + ext

if st.button("Convert to USD", type="primary", use_container_width=True):
    # Write upload to temp file
    with tempfile.NamedTemporaryFile(suffix=".step", delete=False) as tmp_in:
        tmp_in.write(uploaded.getvalue())
        tmp_input = tmp_in.name

    tmp_output = tempfile.mktemp(suffix=ext)

    try:
        ct = CoordTransform(
            input_up=in_up, output_up=out_up,
            input_unit=in_unit, output_unit=out_unit,
        )

        # Import
        with st.spinner("Importing STEP file..."):
            t0 = time.time()
            objects = import_step(tmp_input)
            t_import = time.time() - t0

        st.success(f"Loaded **{len(objects)}** solids in {t_import:.1f}s")

        # Extract colors from STEP file
        obj_colors = None
        if color_mode == "Auto (from STEP file)":
            with st.spinner("Extracting STEP colors..."):
                try:
                    from step2usd.color_reader import read_step_colors, match_freecad_colors
                    color_info = read_step_colors(tmp_input)
                    if color_info and color_info["num_colored_shapes"] > 0:
                        obj_colors_raw = match_freecad_colors(objects, color_info)
                        obj_colors = [c.rgb() if c else None for c in obj_colors_raw]
                        n_colored = sum(1 for c in obj_colors if c is not None)
                        st.info(f"Extracted **{n_colored}** colors from STEP file")
                    else:
                        st.warning("No colors found in STEP file. Using default gray.")
                except Exception as e:
                    st.warning(f"Color extraction failed: {e}. Using default gray.")

        # Tessellate
        with st.spinner("Tessellating geometry..."):
            t0 = time.time()

            if split == "solid":
                meshes = {}
                face_colors_map = {}
                normals_map = {}
                for i, obj in enumerate(objects):
                    label = getattr(obj, "Label", f"Solid_{i}")
                    safe = "".join(c if c.isalnum() or c == "_" else "_" for c in label)
                    if safe and not (safe[0].isalpha() or safe[0] == "_"):
                        safe = "_" + safe

                    oc = [obj_colors[i]] if obj_colors and i < len(obj_colors) else None
                    verts, face_idx, n_tri, fc, norms = tessellate_objects_with_face_colors(
                        [obj], object_colors=oc, linear_deflection=linear_defl)
                    if n_tri == 0:
                        continue
                    if norms:
                        norms = ct.normals(norms)
                        normals_map[safe] = norms
                    verts = ct.vertices(verts)
                    meshes[safe] = (verts, face_idx, n_tri)
                    if fc:
                        face_colors_map[safe] = fc

                colors_dict = {name: manual_color for name in meshes} if manual_color else None
                write_scene(meshes, tmp_output, colors=colors_dict,
                            face_colors_map=face_colors_map or None,
                            normals_map=normals_map or None,
                            root_name=safe_name,
                            meters_per_unit=ct.usd_meters_per_unit,
                            up_axis=ct.usd_up_axis)

                total_verts = sum(len(m[0]) for m in meshes.values())
                total_tris = sum(m[2] for m in meshes.values())

            else:
                verts, face_idx, n_tri, face_colors, norms = tessellate_objects_with_face_colors(
                    objects, object_colors=obj_colors, linear_deflection=linear_defl)
                if norms:
                    norms = ct.normals(norms)
                verts = ct.vertices(verts)
                write_mesh(verts, face_idx, n_tri, tmp_output,
                           prim_name=safe_name, color=manual_color,
                           face_colors=face_colors, normals=norms,
                           meters_per_unit=ct.usd_meters_per_unit,
                           up_axis=ct.usd_up_axis)
                total_verts = len(verts)
                total_tris = n_tri

            t_tess = time.time() - t0

        # Stats
        file_size = os.path.getsize(tmp_output)
        col_a, col_b, col_c, col_d = st.columns(4)
        col_a.metric("Vertices", f"{total_verts:,}")
        col_b.metric("Triangles", f"{total_tris:,}")
        col_c.metric("File Size", f"{file_size / 1e6:.1f} MB")
        col_d.metric("Time", f"{t_import + t_tess:.1f}s")

        # Download
        with open(tmp_output, "rb") as f:
            data = f.read()

        st.download_button(
            label=f"Download {output_name}",
            data=data,
            file_name=output_name,
            mime="application/octet-stream",
            use_container_width=True,
        )

    finally:
        for p in [tmp_input, tmp_output]:
            if os.path.exists(p):
                os.unlink(p)

# ─── Footer ──────────────────────────────────────────────────
st.divider()
st.caption("Built with [step2usd](https://github.com/mudumby/step2usd) — FreeCAD + OpenUSD")
