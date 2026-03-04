"""Command-line interface for step2usd."""

import argparse
import os
import sys
import time


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="step2usd",
        description="Convert STEP CAD files to USD (Universal Scene Description).",
        epilog="Requires FreeCAD installed. See README for setup instructions.",
    )

    p.add_argument("input", help="Path to STEP file (.step / .stp)")
    p.add_argument(
        "-o", "--output",
        help="Output path (.usdc for binary [default], .usda for text)")

    tess = p.add_argument_group("tessellation")
    tess.add_argument(
        "--linear-deflection", type=float, default=0.5,
        help="Chord tolerance in file units, lower = finer (default: 0.5)")
    tess.add_argument(
        "--angular-deflection", type=float, default=0.3,
        help="Angular tolerance in radians (default: 0.3)")

    coord = p.add_argument_group("coordinates")
    coord.add_argument("--input-up", choices=["y", "z"], default="z",
                       help="Up axis of input STEP file (default: z)")
    coord.add_argument("--input-unit", choices=["mm", "cm", "m", "in"],
                       default="mm", help="Units of input file (default: mm)")
    coord.add_argument("--output-up", choices=["y", "z"], default="y",
                       help="Up axis for USD output (default: y)")
    coord.add_argument("--output-unit", choices=["mm", "cm", "m", "in"],
                       default="cm", help="Units for USD output (default: cm)")
    coord.add_argument("--scale", type=float, default=1.0,
                       help="Additional uniform scale factor (default: 1.0)")

    group = p.add_argument_group("grouping")
    group.add_argument(
        "--split", choices=["none", "solid"], default="none",
        help="none = single combined mesh (default), solid = one mesh per STEP solid")

    disp = p.add_argument_group("display")
    disp.add_argument(
        "--color", type=float, nargs=3, metavar=("R", "G", "B"),
        help="Display color for mesh, each 0.0-1.0")
    disp.add_argument("--name", help="Root prim name (default: from filename)")

    fc = p.add_argument_group("FreeCAD")
    fc.add_argument(
        "--freecad-lib",
        help="Path to FreeCAD lib directory (overrides FREECAD_LIB env var)")

    p.add_argument("-v", "--verbose", action="store_true",
                   help="Print progress and statistics")
    p.add_argument("-q", "--quiet", action="store_true",
                   help="Suppress all output except errors")
    p.add_argument("--version", action="version",
                   version="%(prog)s 0.1.0")

    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    # Resolve output path
    if args.output:
        output_path = args.output
    else:
        base = os.path.splitext(os.path.basename(args.input))[0]
        output_path = base + ".usdc"

    # Derive root prim name — must be a valid USD identifier
    raw_name = args.name or os.path.splitext(os.path.basename(args.input))[0]
    prim_name = "".join(c if c.isalnum() or c == "_" else "_" for c in raw_name)
    if prim_name and not (prim_name[0].isalpha() or prim_name[0] == "_"):
        prim_name = "_" + prim_name
    if not prim_name:
        prim_name = "Mesh"

    log = (lambda *a, **kw: None) if args.quiet else (
        lambda *a, **kw: print(*a, **kw) if args.verbose else None)
    err = lambda *a, **kw: print(*a, file=sys.stderr, **kw)

    # Step 1: Find FreeCAD
    from step2usd.freecad_finder import setup_freecad, FreeCADNotFoundError
    try:
        fc_path = setup_freecad(args.freecad_lib)
        if fc_path and args.verbose and not args.quiet:
            print(f"FreeCAD lib: {fc_path}")
    except FreeCADNotFoundError as e:
        err(str(e))
        sys.exit(1)

    # Step 2: Import STEP
    from step2usd.tessellator import import_step, tessellate_objects
    from step2usd.usd_writer import write_mesh, write_scene
    from step2usd.coord import CoordTransform

    if not args.quiet:
        print(f"Importing: {os.path.basename(args.input)} ...")

    t0 = time.time()
    objects = import_step(os.path.abspath(args.input))
    t_import = time.time() - t0

    if not args.quiet:
        print(f"  {len(objects)} solids loaded ({t_import:.1f}s)")

    # Step 3: Configure coordinate transform
    ct = CoordTransform(
        input_up=args.input_up,
        output_up=args.output_up,
        input_unit=args.input_unit,
        output_unit=args.output_unit,
        extra_scale=args.scale,
    )

    color = tuple(args.color) if args.color else None

    # Step 4: Tessellate and write
    t0 = time.time()

    if args.split == "solid":
        # One mesh per STEP solid → scene file with children
        meshes = {}
        for i, obj in enumerate(objects):
            label = getattr(obj, "Label", f"Solid_{i}").replace(" ", "_")
            # Make label a valid USD prim name
            safe = "".join(c if c.isalnum() or c == "_" else "_" for c in label)
            if safe and not (safe[0].isalpha() or safe[0] == "_"):
                safe = "_" + safe

            verts, face_idx, n_tri = tessellate_objects(
                [obj],
                linear_deflection=args.linear_deflection,
                angular_deflection=args.angular_deflection)

            if n_tri == 0:
                continue

            verts = ct.vertices(verts)
            meshes[safe] = (verts, face_idx, n_tri)

        colors = {name: color for name in meshes} if color else None
        write_scene(meshes, output_path, colors=colors,
                    root_name=prim_name,
                    meters_per_unit=ct.usd_meters_per_unit,
                    up_axis=ct.usd_up_axis)

        t_tess = time.time() - t0
        total_tris = sum(m[2] for m in meshes.values())
        if not args.quiet:
            print(f"  {len(meshes)} meshes, {total_tris:,} triangles ({t_tess:.1f}s)")

    else:
        # Single combined mesh
        verts, face_idx, n_tri = tessellate_objects(
            objects,
            linear_deflection=args.linear_deflection,
            angular_deflection=args.angular_deflection)

        verts = ct.vertices(verts)

        write_mesh(verts, face_idx, n_tri, output_path,
                   prim_name=prim_name, color=color,
                   meters_per_unit=ct.usd_meters_per_unit,
                   up_axis=ct.usd_up_axis)

        t_tess = time.time() - t0
        if not args.quiet:
            print(f"  {len(verts):,} vertices, {n_tri:,} triangles ({t_tess:.1f}s)")

    size_mb = os.path.getsize(output_path) / 1e6
    if not args.quiet:
        print(f"Wrote: {output_path} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
