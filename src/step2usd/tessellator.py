"""STEP file import and B-rep tessellation via FreeCAD.

This module requires FreeCAD to be importable. Call
``freecad_finder.setup_freecad()`` before importing this module.
"""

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
