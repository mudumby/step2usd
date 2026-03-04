"""Extract per-shape and per-face colors from STEP files using OCC XCAF.

Uses OpenCascade's XDE (Extended Data Exchange) framework via pythonocc
to read color attributes embedded in STEP files. This works in headless
mode (no GUI required).

Requires OCC.Core, typically bundled with FreeCAD or pythonocc-core.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ShapeColor:
    """Color extracted from a STEP file shape."""
    r: float
    g: float
    b: float
    a: float = 1.0

    def rgb(self) -> tuple[float, float, float]:
        return (self.r, self.g, self.b)

    def rgba(self) -> tuple[float, float, float, float]:
        return (self.r, self.g, self.b, self.a)


def _require_occ():
    """Import OCC.Core modules; raise clear error if unavailable."""
    try:
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFDoc import (
            XCAFDoc_DocumentTool,
            XCAFDoc_ColorSurf,
            XCAFDoc_ColorGen,
            XCAFDoc_ColorCurv,
        )
        from OCC.Core.TDF import TDF_LabelSequence
        from OCC.Core.Quantity import Quantity_Color, Quantity_TOC_RGB
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.BRep import BRep_Tool
        return True
    except ImportError:
        return False


def read_step_colors(step_path: str) -> dict:
    """Read a STEP file and extract per-shape color information.

    Returns a dict with:
        - "shapes": list of (TopoDS_Shape, ShapeColor | None) tuples
        - "shape_colors": dict mapping shape hash → ShapeColor
        - "face_colors": dict mapping (shape_idx, face_idx) → ShapeColor
        - "default_color": ShapeColor | None (most common color, if any)

    If OCC.Core is not available, returns None.
    """
    if not _require_occ():
        return None

    from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFDoc import (
        XCAFDoc_DocumentTool,
        XCAFDoc_ColorSurf,
        XCAFDoc_ColorGen,
        XCAFDoc_ColorCurv,
    )
    from OCC.Core.TDF import TDF_LabelSequence
    from OCC.Core.Quantity import Quantity_Color, Quantity_TOC_RGB
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID, TopAbs_COMPOUND
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.XCAFApp import XCAFApp_Application

    # Create XCAF document
    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document("MDTV-XCAF")
    app.InitDocument(doc)

    # Read STEP with color mode enabled
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    reader.SetNameMode(True)

    status = reader.ReadFile(step_path)
    if status != 1:  # IFSelect_RetDone
        return None

    if not reader.Transfer(doc):
        return None

    color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())

    def _get_shape_color(shape, color_types=None) -> ShapeColor | None:
        """Try to get color for a TopoDS_Shape."""
        if color_types is None:
            color_types = [XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_ColorCurv]

        c = Quantity_Color(0.0, 0.0, 0.0, Quantity_TOC_RGB)
        for ct in color_types:
            try:
                if color_tool.GetColor(shape, ct, c):
                    return ShapeColor(r=c.Red(), g=c.Green(), b=c.Blue())
            except Exception:
                continue
        return None

    # Collect all shape labels
    all_labels = TDF_LabelSequence()
    shape_tool.GetShapes(all_labels)

    # Build per-shape and per-face color maps
    shape_colors = {}  # index → ShapeColor
    face_colors = {}   # (shape_idx, face_idx) → ShapeColor
    shapes_with_colors = []  # [(TopoDS_Shape, ShapeColor | None)]
    color_counts = {}  # track most common color

    for i in range(1, all_labels.Length() + 1):
        label = all_labels.Value(i)
        shape = shape_tool.GetShape(label)

        if shape.IsNull():
            continue

        # Get color for the whole shape
        sc = _get_shape_color(shape)
        shapes_with_colors.append((shape, sc))

        if sc:
            key = (round(sc.r, 4), round(sc.g, 4), round(sc.b, 4))
            shape_colors[i - 1] = sc
            color_counts[key] = color_counts.get(key, 0) + 1

        # Check per-face colors
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        face_idx = 0
        while explorer.More():
            face = topods.Face(explorer.Current())
            fc = _get_shape_color(face)
            if fc:
                face_colors[(i - 1, face_idx)] = fc
                key = (round(fc.r, 4), round(fc.g, 4), round(fc.b, 4))
                color_counts[key] = color_counts.get(key, 0) + 1
            face_idx += 1
            explorer.Next()

    # Determine default (most common) color
    default_color = None
    if color_counts:
        most_common = max(color_counts, key=color_counts.get)
        default_color = ShapeColor(*most_common)

    return {
        "shapes": shapes_with_colors,
        "shape_colors": shape_colors,
        "face_colors": face_colors,
        "default_color": default_color,
        "num_colored_shapes": sum(1 for _, c in shapes_with_colors if c),
        "num_total_shapes": len(shapes_with_colors),
    }


def match_freecad_colors(
    freecad_objects: list,
    color_info: dict,
) -> list[ShapeColor | None]:
    """Match FreeCAD objects to XCAF colors.

    Uses bounding box comparison to match FreeCAD Part::Feature objects
    to XCAF shapes that have color data. Falls back to the default
    (most common) color from the STEP file.

    Args:
        freecad_objects: List of FreeCAD objects from import_step().
        color_info: Dict returned by read_step_colors().

    Returns:
        List of ShapeColor (one per FreeCAD object), or None for uncolored.
    """
    if not color_info or not color_info["shapes"]:
        return [None] * len(freecad_objects)

    default = color_info.get("default_color")

    # Check if all XCAF shapes share one color — fast path
    unique_colors = set()
    for _, sc in color_info["shapes"]:
        if sc:
            unique_colors.add((round(sc.r, 4), round(sc.g, 4), round(sc.b, 4)))
    if len(unique_colors) <= 1 and default:
        return [default] * len(freecad_objects)

    # Multiple colors — try bounding box matching
    try:
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        # Build bounding box → color lookup from XCAF shapes
        bb_to_color = {}
        for shape, color in color_info["shapes"]:
            if shape.IsNull() or color is None:
                continue
            try:
                bbox = Bnd_Box()
                brepbndlib.Add(shape, bbox)
                xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
                bb_key = (
                    round(xmin, 1), round(ymin, 1), round(zmin, 1),
                    round(xmax, 1), round(ymax, 1), round(zmax, 1),
                )
                bb_to_color[bb_key] = color
            except Exception:
                continue

        result = []
        for obj in freecad_objects:
            if not hasattr(obj, "Shape") or obj.Shape.isNull():
                result.append(default)
                continue

            bb = obj.Shape.BoundBox
            fc_key = (
                round(bb.XMin, 1), round(bb.YMin, 1), round(bb.ZMin, 1),
                round(bb.XMax, 1), round(bb.YMax, 1), round(bb.ZMax, 1),
            )
            result.append(bb_to_color.get(fc_key, default))

        return result

    except ImportError:
        # OCC bounding box libs not available — use default for all
        return [default] * len(freecad_objects)
