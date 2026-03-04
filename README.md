# step2usd

Convert STEP CAD files to USD (Universal Scene Description).

Uses [FreeCAD](https://www.freecad.org/) for B-rep tessellation and [OpenUSD](https://openusd.org/) (usd-core) for output. Produces high-fidelity triangle meshes directly from STEP solids — no intermediate STL, no decimation artifacts.

## Quick Start

### Prerequisites

- **FreeCAD 0.21+** — [Download](https://www.freecad.org/downloads.php) or `brew install --cask freecad` (macOS)
- **Python 3.10 or 3.11**

### Install

```bash
pip install step2usd
```

### Convert

```bash
# Using FreeCAD's Python (recommended — avoids version mismatch):
/Applications/FreeCAD.app/Contents/Resources/bin/python -m step2usd model.step

# Or with system Python + FREECAD_LIB set:
export FREECAD_LIB=/Applications/FreeCAD.app/Contents/Resources/lib
step2usd model.step -o model.usdc
```

## Usage

```
step2usd input.step [-o output.usdc] [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `-o, --output PATH` | `<input>.usdc` | Output path. `.usdc` = binary, `.usda` = text |
| `--linear-deflection F` | `0.5` | Tessellation chord tolerance (lower = finer) |
| `--angular-deflection F` | `0.3` | Tessellation angular tolerance (radians) |
| `--split {none,solid}` | `none` | `none` = single mesh, `solid` = per STEP solid |
| `--input-up {y,z}` | `z` | Input file up axis |
| `--input-unit {mm,cm,m,in}` | `mm` | Input file units |
| `--output-up {y,z}` | `y` | USD output up axis |
| `--output-unit {mm,cm,m,in}` | `cm` | USD output units |
| `--scale F` | `1.0` | Additional scale factor |
| `--color R G B` | — | Display color (0.0–1.0 each) |
| `--name NAME` | from filename | Root prim name |
| `--freecad-lib PATH` | auto-detect | FreeCAD lib directory |
| `-v, --verbose` | | Print progress |

### Examples

```bash
# Basic conversion (STEP → USDC)
step2usd bracket.step

# Text format output
step2usd bracket.step -o bracket.usda

# High-quality tessellation, split by solid
step2usd assembly.step --split solid --linear-deflection 0.1 -v

# Custom units (STEP in meters, output in millimeters)
step2usd part.step --input-unit m --output-unit mm
```

## Python Library

```python
from step2usd.freecad_finder import setup_freecad
setup_freecad()

from step2usd.tessellator import import_step, tessellate_objects
from step2usd import CoordTransform, write_mesh

# Import and tessellate
objects = import_step("model.step")
verts, faces, n_tris = tessellate_objects(objects)

# Transform coordinates (Z-up mm → Y-up cm)
ct = CoordTransform()
verts = ct.vertices(verts)

# Write USD
write_mesh(verts, faces, n_tris, "model.usdc", prim_name="Model")
```

## How It Works

1. FreeCAD imports the STEP file, parsing exact B-rep (boundary representation) geometry
2. Each solid face is tessellated into triangles using FreeCAD's mesher
3. Coordinates are transformed from STEP frame (typically Z-up, mm) to USD frame (Y-up, cm)
4. Triangle meshes are written as USD `Mesh` prims with proper stage metadata

## FreeCAD Setup

FreeCAD is not pip-installable — it must be installed as a system application.

| Platform | Install | Lib Path |
|---|---|---|
| **macOS** | `brew install --cask freecad` | `/Applications/FreeCAD.app/Contents/Resources/lib` |
| **Linux** | `sudo apt install freecad` | `/usr/lib/freecad-python3/lib` |
| **Windows** | [freecad.org](https://www.freecad.org/downloads.php) | `C:\Program Files\FreeCAD 0.21\bin` |

Tell step2usd where FreeCAD is (pick one):
- Set `FREECAD_LIB` environment variable
- Pass `--freecad-lib /path/to/lib`
- Run with FreeCAD's bundled Python: `/path/to/freecad/bin/python -m step2usd`

## License

MIT
