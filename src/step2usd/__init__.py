"""step2usd — Convert STEP CAD files to USD (Universal Scene Description).

Usage as a library::

    from step2usd.freecad_finder import setup_freecad
    setup_freecad()

    from step2usd import import_step, tessellate_objects, CoordTransform, write_mesh

    objects = import_step("model.step")
    verts, faces, n_tris = tessellate_objects(objects)

    ct = CoordTransform()  # Z-up mm → Y-up cm
    verts = ct.vertices(verts)

    write_mesh(verts, faces, n_tris, "model.usdc")
"""

__version__ = "0.1.0"

# Re-export public API (lazy — tessellator requires FreeCAD on sys.path)
from step2usd.coord import CoordTransform
from step2usd.usd_writer import write_mesh, write_scene

__all__ = [
    "CoordTransform",
    "write_mesh",
    "write_scene",
    # These require FreeCAD — import from step2usd.tessellator directly:
    # "import_step",
    # "tessellate_objects",
]
