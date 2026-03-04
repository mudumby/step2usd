"""STEP file import and B-rep tessellation via FreeCAD.

This module requires FreeCAD to be importable. Call
``freecad_finder.setup_freecad()`` before importing this module.
"""

from __future__ import annotations

import math

import FreeCAD
import Part


def import_step(step_path: str) -> list:
    """Import a STEP file and return its solid objects.

    Args:
        step_path: Absolute path to a .step / .stp file.

    Returns:
        List of FreeCAD Part::Feature objects that have non-null shapes.
    """
    doc = FreeCAD.newDocument("step2usd_import")
    Part.insert(step_path, doc.Name)
    objects = [obj for obj in doc.Objects
               if hasattr(obj, "Shape") and not obj.Shape.isNull()]
    return objects


def _compute_face_normals(face, verts, triangles):
    """Compute per-vertex normals from the B-rep surface.

    For each tessellated vertex, projects it onto the B-rep face to get
    the true surface normal. Falls back to flat triangle normals on error.

    Args:
        face: FreeCAD Part.Face (the B-rep face).
        verts: List of FreeCAD Vector vertices from tessellate().
        triangles: List of triangle index tuples from tessellate().

    Returns:
        List of (nx, ny, nz) normal tuples, one per vertex.
    """
    normals = [None] * len(verts)
    reversed_face = face.Orientation == "Reversed"

    # Try B-rep surface normals for each vertex
    surface = face.Surface
    try:
        for i, v in enumerate(verts):
            try:
                u, v_param = surface.parameter(v)
                n = face.normalAt(u, v_param)
                if reversed_face:
                    n = -n
                length = n.Length
                if length > 1e-10:
                    normals[i] = (n.x / length, n.y / length, n.z / length)
            except Exception:
                pass
    except Exception:
        pass

    # Fill any missing normals with flat triangle normals
    for tri in triangles:
        i0, i1, i2 = tri
        if normals[i0] is not None and normals[i1] is not None and normals[i2] is not None:
            continue
        v0, v1, v2 = verts[i0], verts[i1], verts[i2]
        e1x, e1y, e1z = v1.x - v0.x, v1.y - v0.y, v1.z - v0.z
        e2x, e2y, e2z = v2.x - v0.x, v2.y - v0.y, v2.z - v0.z
        nx = e1y * e2z - e1z * e2y
        ny = e1z * e2x - e1x * e2z
        nz = e1x * e2y - e1y * e2x
        length = (nx * nx + ny * ny + nz * nz) ** 0.5
        if length > 1e-10:
            flat = (nx / length, ny / length, nz / length)
        else:
            flat = (0.0, 1.0, 0.0)
        for idx in (i0, i1, i2):
            if normals[idx] is None:
                normals[idx] = flat

    # Final fallback
    for i in range(len(normals)):
        if normals[i] is None:
            normals[i] = (0.0, 1.0, 0.0)

    return normals


def _compute_flat_normals(verts, triangles):
    """Compute flat per-vertex normals from triangle cross products.

    Faster than B-rep surface normals but gives faceted appearance.
    Each vertex gets the normal of its triangle (no smoothing).

    Args:
        verts: List of (x, y, z) tuples (already offset-adjusted).
        triangles: Flat list of vertex indices (3 per triangle).

    Returns:
        List of (nx, ny, nz) tuples, one per vertex.
    """
    normals = [(0.0, 1.0, 0.0)] * len(verts)

    for t in range(0, len(triangles), 3):
        i0, i1, i2 = triangles[t], triangles[t + 1], triangles[t + 2]
        v0, v1, v2 = verts[i0], verts[i1], verts[i2]
        e1x, e1y, e1z = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        e2x, e2y, e2z = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx = e1y * e2z - e1z * e2y
        ny = e1z * e2x - e1x * e2z
        nz = e1x * e2y - e1y * e2x
        length = (nx * nx + ny * ny + nz * nz) ** 0.5
        if length > 1e-10:
            n = (nx / length, ny / length, nz / length)
        else:
            n = (0.0, 1.0, 0.0)
        normals[i0] = n
        normals[i1] = n
        normals[i2] = n

    return normals


def tessellate_objects(
    objects: list,
    linear_deflection: float = 0.5,
    angular_deflection: float = 0.3,
    origin: tuple[float, float, float] | None = None,
) -> tuple[list[tuple], list[int], int]:
    """Tessellate FreeCAD objects into triangle mesh data.

    Vertices are returned in the STEP file's native coordinate frame
    (no axis remapping or unit conversion). Apply ``CoordTransform``
    afterwards to convert to USD conventions.

    Args:
        objects: FreeCAD Part::Feature objects from ``import_step()``.
        linear_deflection: Tessellation chord tolerance in file units
            (typically mm). Lower values → finer mesh, more triangles.
        angular_deflection: Tessellation angular tolerance in radians.
        origin: Optional (x, y, z) offset to subtract from every vertex
            before returning. Useful for centering geometry around a
            local frame origin (e.g. per-link origins in a robot arm).

    Returns:
        (verts, face_indices, num_triangles) where:
        - verts is a list of (x, y, z) float tuples
        - face_indices is a flat list of vertex indices (3 per triangle)
        - num_triangles is len(face_indices) // 3
    """
    all_verts: list[tuple[float, float, float]] = []
    all_face_indices: list[int] = []
    vert_offset = 0

    ox, oy, oz = origin if origin else (0.0, 0.0, 0.0)

    for obj in objects:
        if not hasattr(obj, "Shape") or obj.Shape.isNull():
            continue

        for face in obj.Shape.Faces:
            try:
                verts, triangles = face.tessellate(linear_deflection)
            except Exception:
                continue

            for v in verts:
                all_verts.append((v.x - ox, v.y - oy, v.z - oz))

            for tri in triangles:
                all_face_indices.extend([
                    tri[0] + vert_offset,
                    tri[1] + vert_offset,
                    tri[2] + vert_offset,
                ])

            vert_offset += len(verts)

    num_tris = len(all_face_indices) // 3
    return all_verts, all_face_indices, num_tris


def tessellate_objects_with_face_colors(
    objects: list,
    object_colors: list | None = None,
    linear_deflection: float = 0.5,
    angular_deflection: float = 0.3,
    origin: tuple[float, float, float] | None = None,
    compute_normals: bool = True,
) -> tuple[list[tuple], list[int], int, list[tuple] | None, list[tuple] | None]:
    """Tessellate objects and track per-face colors and normals.

    Like ``tessellate_objects`` but also returns per-face color and
    per-vertex normal arrays for high-fidelity USD output.

    Args:
        objects: FreeCAD Part::Feature objects.
        object_colors: Optional list of (r, g, b) tuples, one per object.
            If provided, each face inherits its parent object's color.
        linear_deflection: Tessellation chord tolerance.
        angular_deflection: Angular tolerance in radians.
        origin: Optional origin offset.
        compute_normals: If True, compute per-vertex normals from B-rep
            surface. Gives sharp edges between faces, smooth within.

    Returns:
        (verts, face_indices, num_triangles, face_colors, normals) where:
        - face_colors is a list of (r, g, b) tuples, one per triangle,
          or None if no colors were provided.
        - normals is a list of (nx, ny, nz) tuples, one per vertex,
          or None if compute_normals is False.
    """
    all_verts: list[tuple[float, float, float]] = []
    all_normals: list[tuple[float, float, float]] = []
    all_face_indices: list[int] = []
    all_face_colors: list[tuple[float, float, float]] = []
    vert_offset = 0
    has_colors = object_colors is not None

    ox, oy, oz = origin if origin else (0.0, 0.0, 0.0)

    for obj_idx, obj in enumerate(objects):
        if not hasattr(obj, "Shape") or obj.Shape.isNull():
            continue

        obj_color = object_colors[obj_idx] if has_colors and obj_idx < len(object_colors) else None

        for face in obj.Shape.Faces:
            try:
                verts, triangles = face.tessellate(linear_deflection)
            except Exception:
                continue

            if not verts or not triangles:
                continue

            # Collect vertices
            face_vert_start = len(all_verts)
            for v in verts:
                all_verts.append((v.x - ox, v.y - oy, v.z - oz))

            # Collect face indices
            face_tri_start = len(all_face_indices)
            for tri in triangles:
                all_face_indices.extend([
                    tri[0] + vert_offset,
                    tri[1] + vert_offset,
                    tri[2] + vert_offset,
                ])
                if has_colors and obj_color is not None:
                    all_face_colors.append(obj_color)

            # Compute normals for this B-rep face's vertices
            # Averaging triangle normals per vertex gives smooth shading
            # within the face. Vertices are NOT shared across faces, so
            # edges between B-rep faces stay sharp automatically.
            if compute_normals:
                nv = len(verts)
                accum = [[0.0, 0.0, 0.0] for _ in range(nv)]
                for tri in triangles:
                    i0, i1, i2 = tri
                    v0 = all_verts[face_vert_start + i0]
                    v1 = all_verts[face_vert_start + i1]
                    v2 = all_verts[face_vert_start + i2]
                    e1x, e1y, e1z = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
                    e2x, e2y, e2z = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
                    nx = e1y * e2z - e1z * e2y
                    ny = e1z * e2x - e1x * e2z
                    nz = e1x * e2y - e1y * e2x
                    accum[i0][0] += nx; accum[i0][1] += ny; accum[i0][2] += nz
                    accum[i1][0] += nx; accum[i1][1] += ny; accum[i1][2] += nz
                    accum[i2][0] += nx; accum[i2][1] += ny; accum[i2][2] += nz
                for a in accum:
                    length = (a[0]*a[0] + a[1]*a[1] + a[2]*a[2]) ** 0.5
                    if length > 1e-10:
                        all_normals.append((a[0]/length, a[1]/length, a[2]/length))
                    else:
                        all_normals.append((0.0, 1.0, 0.0))

            vert_offset += len(verts)

    num_tris = len(all_face_indices) // 3
    face_colors_out = all_face_colors if all_face_colors else None
    normals_out = all_normals if all_normals else None
    return all_verts, all_face_indices, num_tris, face_colors_out, normals_out


def get_bounding_box(obj) -> dict | None:
    """Get bounding box of a FreeCAD object.

    Returns dict with keys: xmin, xmax, ymin, ymax, zmin, zmax,
    or None if the object has no shape.
    """
    if not hasattr(obj, "Shape") or obj.Shape.isNull():
        return None
    bb = obj.Shape.BoundBox
    return {
        "xmin": bb.XMin, "xmax": bb.XMax,
        "ymin": bb.YMin, "ymax": bb.YMax,
        "zmin": bb.ZMin, "zmax": bb.ZMax,
    }
