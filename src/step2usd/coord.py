"""Coordinate system transforms for STEP → USD conversion.

STEP files are typically Z-up in millimeters.
USD convention is Y-up in centimeters (metersPerUnit=0.01).
This module handles the axis remapping and unit scaling.
"""

from dataclasses import dataclass
from typing import Literal

UpAxis = Literal["y", "z"]
Unit = Literal["mm", "cm", "m", "in"]

UNIT_TO_METERS = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254}


@dataclass
class CoordTransform:
    """Configurable coordinate system transform.

    Defaults convert STEP convention (Z-up, mm) to USD convention (Y-up, cm).
    """

    input_up: UpAxis = "z"
    output_up: UpAxis = "y"
    input_unit: Unit = "mm"
    output_unit: Unit = "cm"
    extra_scale: float = 1.0

    @property
    def scale(self) -> float:
        return (UNIT_TO_METERS[self.input_unit]
                / UNIT_TO_METERS[self.output_unit]
                * self.extra_scale)

    @property
    def usd_meters_per_unit(self) -> float:
        return UNIT_TO_METERS[self.output_unit]

    @property
    def usd_up_axis(self) -> str:
        return "Y" if self.output_up == "y" else "Z"

    def vertex(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        """Transform a single vertex."""
        s = self.scale
        if self.input_up == "z" and self.output_up == "y":
            return (x * s, z * s, -y * s)
        if self.input_up == "y" and self.output_up == "z":
            return (x * s, -z * s, y * s)
        # Same axis — scale only
        return (x * s, y * s, z * s)

    def vertices(self, verts: list[tuple]) -> list[tuple[float, float, float]]:
        """Transform a list of (x, y, z) tuples."""
        return [self.vertex(*v) for v in verts]

    def normal(self, nx: float, ny: float, nz: float) -> tuple[float, float, float]:
        """Transform a normal vector (rotation only, no scaling)."""
        if self.input_up == "z" and self.output_up == "y":
            return (nx, nz, -ny)
        if self.input_up == "y" and self.output_up == "z":
            return (nx, -nz, ny)
        return (nx, ny, nz)

    def normals(self, norms: list[tuple]) -> list[tuple[float, float, float]]:
        """Transform a list of (nx, ny, nz) normal tuples."""
        return [self.normal(*n) for n in norms]
