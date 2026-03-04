"""Cross-platform FreeCAD installation discovery.

FreeCAD is a system-level application (not pip-installable). This module
finds the FreeCAD Python library path so we can import FreeCAD and Part.
"""

import glob
import os
import sys


class FreeCADNotFoundError(ImportError):
    pass


_INSTALL_HELP = """\
FreeCAD not found. Install FreeCAD and tell step2usd where to find it:

  Option 1:  Set the FREECAD_LIB environment variable
             export FREECAD_LIB=/path/to/freecad/lib

  Option 2:  Pass --freecad-lib /path/to/freecad/lib

  Option 3:  Run with FreeCAD's bundled Python
             /path/to/freecad/bin/python -m step2usd ...

Common FreeCAD lib locations:
  macOS:   /Applications/FreeCAD.app/Contents/Resources/lib
  Linux:   /usr/lib/freecad-python3/lib  or  /usr/lib/freecad/lib
  Windows: C:\\Program Files\\FreeCAD 0.21\\bin

Install FreeCAD:
  macOS:   brew install --cask freecad
  Linux:   sudo apt install freecad
  Windows: https://www.freecad.org/downloads.php
"""


def _check_path(path: str) -> bool:
    """Check if a directory looks like a valid FreeCAD lib path."""
    if not os.path.isdir(path):
        return False
    for name in ("FreeCAD.so", "FreeCAD.pyd", "FreeCAD.dylib", "FreeCAD"):
        if os.path.exists(os.path.join(path, name)):
            return True
    # Also check for FreeCAD as a directory (some installations)
    fc_dir = os.path.join(path, "FreeCAD")
    if os.path.isdir(fc_dir) and os.path.exists(
            os.path.join(fc_dir, "__init__.py")):
        return True
    return False


def _discover() -> str | None:
    """Auto-detect FreeCAD lib path based on platform."""
    platform = sys.platform

    candidates = []

    if platform == "darwin":
        candidates = [
            "/Applications/FreeCAD.app/Contents/Resources/lib",
            os.path.expanduser(
                "~/Applications/FreeCAD.app/Contents/Resources/lib"),
        ]
    elif platform.startswith("linux"):
        candidates = [
            "/usr/lib/freecad-python3/lib",
            "/usr/lib/freecad/lib",
            "/usr/lib64/freecad/lib",
            "/usr/share/freecad/lib",
            "/snap/freecad/current/usr/lib/freecad-python3/lib",
            "/snap/freecad/current/usr/lib/freecad/lib",
        ]
    elif platform == "win32":
        prog = os.environ.get("ProgramFiles", "C:\\Program Files")
        for d in glob.glob(os.path.join(prog, "FreeCAD*")):
            candidates.append(os.path.join(d, "bin"))
            candidates.append(os.path.join(d, "lib"))

    for path in candidates:
        if _check_path(path):
            return path

    return None


def _already_available() -> bool:
    """Check if FreeCAD is already importable (e.g. running FreeCAD's Python)."""
    try:
        import FreeCAD  # noqa: F401
        return True
    except ImportError:
        return False


def setup_freecad(lib_path: str | None = None) -> str | None:
    """Find FreeCAD and add its lib directory to sys.path.

    Priority:
      1. Explicit lib_path argument (from --freecad-lib CLI flag)
      2. FREECAD_LIB environment variable
      3. Already importable (running FreeCAD's own Python)
      4. Auto-detection per platform

    Returns the lib path used, or None if FreeCAD was already importable.
    Raises FreeCADNotFoundError with helpful install instructions on failure.
    """
    # Explicit path
    path = lib_path or os.environ.get("FREECAD_LIB")
    if path:
        if not _check_path(path):
            raise FreeCADNotFoundError(
                f"FreeCAD lib not found at: {path}\n"
                "Verify the path contains FreeCAD Python modules.\n\n"
                + _INSTALL_HELP)
        sys.path.insert(0, path)
        return path

    # Already available (e.g. FreeCAD's own Python)
    if _already_available():
        return None

    # Auto-detect
    path = _discover()
    if path:
        sys.path.insert(0, path)
        return path

    raise FreeCADNotFoundError(_INSTALL_HELP)
