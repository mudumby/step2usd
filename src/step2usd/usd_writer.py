"""USD mesh writing via Pixar's pxr (usd-core).

Writes tessellated geometry to .usdc (binary) or .usda (text) files.
Format is determined by the output file extension.
"""

import os
import sys

# Try normal import first; fall back to STEP2USD_PXR_PATH env var
try:
    from pxr import Gf, Sdf, Usd, UsdGeom, Vt
except ImportError:
    _pxr_path = os.environ.get("STEP2USD_PXR_PATH")
    if _pxr_path:
        sys.path.insert(0, _pxr_path)
        from pxr import Gf, Sdf, Usd, UsdGeom, Vt
    else:
        raise ImportError(
            "pxr (usd-core) not found. Install with:\n"
            "  pip install usd-core\n\n"
            "If using FreeCAD's Python, set STEP2USD_PXR_PATH to the\n"
            "site-packages directory containing pxr. For example:\n"
            "  export STEP2USD_PXR_PATH=/path/to/venv/lib/python3.11/site-packages"
        )


def write_mesh(
    verts: list[tuple[float, float, float]],
    face_indices: list[int],
    num_tris: int,
    output_path: str,
    prim_name: str = "Mesh",
    color: tuple[float, float, float] | None = None,
    meters_per_unit: float = 0.01,
    up_axis: str = "Y",
) -> str:
    """Write a single mesh to a USD file.

    Args:
        verts: List of (x, y, z) vertex positions (already transformed).
        face_indices: Flat list of triangle vertex indices.
        num_tris: Number of triangles.
        output_path: Output file path. Extension determines format:
            .usdc → binary (Crate), .usda → text (ASCII).
        prim_name: Name for the root Xform prim.
        color: Optional (r, g, b) display color, each 0.0–1.0.
        meters_per_unit: USD stage metadata (default 0.01 = centimeters).
        up_axis: "Y" or "Z" for USD stage metadata.

    Returns:
        The output_path written.
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    stage = Usd.Stage.CreateNew(output_path)
    stage.SetMetadata("metersPerUnit", meters_per_unit)
    stage.SetMetadata("upAxis", UsdGeom.Tokens.y if up_axis == "Y"
                      else UsdGeom.Tokens.z)

    root = UsdGeom.Xform.Define(stage, f"/{prim_name}")
    mesh_prim = UsdGeom.Mesh.Define(stage, f"/{prim_name}/Geo")

    # Points
    points = Vt.Vec3fArray(len(verts))
    for i, v in enumerate(verts):
        points[i] = Gf.Vec3f(v[0], v[1], v[2])
    mesh_prim.GetPointsAttr().Set(points)

    # Triangle faces
    mesh_prim.GetFaceVertexCountsAttr().Set(Vt.IntArray([3] * num_tris))
    mesh_prim.GetFaceVertexIndicesAttr().Set(Vt.IntArray(face_indices))
    mesh_prim.GetSubdivisionSchemeAttr().Set("none")

    # Display color
    if color:
        primvar_api = UsdGeom.PrimvarsAPI(mesh_prim)
        cpv = primvar_api.CreatePrimvar(
            "displayColor", Sdf.ValueTypeNames.Color3fArray,
            UsdGeom.Tokens.constant)
        cpv.Set(Vt.Vec3fArray([Gf.Vec3f(*color)]))

    stage.SetDefaultPrim(root.GetPrim())
    stage.GetRootLayer().Save()
    return output_path


def write_scene(
    meshes: dict[str, tuple[list, list, int]],
    output_path: str,
    colors: dict[str, tuple[float, float, float]] | None = None,
    root_name: str = "Root",
    meters_per_unit: float = 0.01,
    up_axis: str = "Y",
) -> str:
    """Write multiple meshes into a single USD scene.

    Each mesh becomes a child Xform/Mesh under the root prim.

    Args:
        meshes: Dict mapping prim_name → (verts, face_indices, num_tris).
        output_path: Output file path (.usdc or .usda).
        colors: Optional dict mapping prim_name → (r, g, b) color.
        root_name: Name for the root assembly prim.
        meters_per_unit: USD stage metadata.
        up_axis: "Y" or "Z".

    Returns:
        The output_path written.
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    stage = Usd.Stage.CreateNew(output_path)
    stage.SetMetadata("metersPerUnit", meters_per_unit)
    stage.SetMetadata("upAxis", UsdGeom.Tokens.y if up_axis == "Y"
                      else UsdGeom.Tokens.z)

    root = UsdGeom.Xform.Define(stage, f"/{root_name}")
    stage.SetDefaultPrim(root.GetPrim())

    for name, (verts, face_indices, num_tris) in meshes.items():
        if num_tris == 0:
            continue

        xform = UsdGeom.Xform.Define(stage, f"/{root_name}/{name}")
        mesh_prim = UsdGeom.Mesh.Define(stage, f"/{root_name}/{name}/Geo")

        points = Vt.Vec3fArray(len(verts))
        for i, v in enumerate(verts):
            points[i] = Gf.Vec3f(v[0], v[1], v[2])
        mesh_prim.GetPointsAttr().Set(points)

        mesh_prim.GetFaceVertexCountsAttr().Set(Vt.IntArray([3] * num_tris))
        mesh_prim.GetFaceVertexIndicesAttr().Set(Vt.IntArray(face_indices))
        mesh_prim.GetSubdivisionSchemeAttr().Set("none")

        color = (colors or {}).get(name)
        if color:
            primvar_api = UsdGeom.PrimvarsAPI(mesh_prim)
            cpv = primvar_api.CreatePrimvar(
                "displayColor", Sdf.ValueTypeNames.Color3fArray,
                UsdGeom.Tokens.constant)
            cpv.Set(Vt.Vec3fArray([Gf.Vec3f(*color)]))

    stage.GetRootLayer().Save()
    return output_path
