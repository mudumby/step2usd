#!/usr/bin/env python3
"""
OpenArm 7-DOF Robotic Arm — STEP → USD Scene Builder
=====================================================

Demonstrates using step2usd as a library to build a robot-specific
USD scene with:
  - Per-link mesh assets from STEP geometry
  - Joint hierarchy with kinematic origins and limits
  - PLM metadata (plm: namespace) on all prims
  - operationalState VariantSets on all joints

This is the robotics-specific consumer of the generic step2usd library.
The library handles STEP import, tessellation, coordinate transforms,
and USD mesh writing. This script adds the OpenArm joint hierarchy,
link classification, and PLM metadata on top.

Usage:
  /Applications/FreeCAD.app/Contents/Resources/bin/python openarm_scene.py

Requires:
  - step2usd (pip install step2usd)
  - FreeCAD installed
  - OpenArm STEP file in ../step_files/
  - openarm_description repo in ../openarm_description/
"""

import math
import os
import sys

import yaml

# ─── Setup ────────────────────────────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))

STEP_FILE = os.path.join(PROJECT_DIR, "step_files", "OpenArm_v1.1_leader.STEP")
ARM_CONFIG = os.path.join(PROJECT_DIR, "openarm_description", "config", "arm", "v10")
ASSETS_DIR = os.path.join(PROJECT_DIR, "assets", "meshes")
OUTPUT_USDA = os.path.join(PROJECT_DIR, "openarm_scene.usda")
OUTPUT_USDC = os.path.join(PROJECT_DIR, "openarm_scene.usdc")

# ─── step2usd setup ──────────────────────────────────────────
from step2usd.freecad_finder import setup_freecad
setup_freecad()

from step2usd.tessellator import import_step, tessellate_objects
from step2usd.coord import CoordTransform
from step2usd.usd_writer import write_mesh
from pxr import Usd, UsdGeom, Sdf, Gf, Vt, Kind

# Coordinate transform: STEP Z-up mm → USD Y-up cm
CT = CoordTransform(input_up="z", output_up="y", input_unit="mm", output_unit="cm")


# ─── OpenArm-specific configuration ──────────────────────────

JOINTS = [
    {"name": "joint1", "child": "Link1", "urdf_axis": (0, 0, 1),
     "desc": "Shoulder Yaw — Vertical axis rotation"},
    {"name": "joint2", "child": "Link2", "urdf_axis": (-1, 0, 0),
     "desc": "Shoulder Pitch — Forward/back tilt"},
    {"name": "joint3", "child": "Link3", "urdf_axis": (0, 0, 1),
     "desc": "Upper Arm Roll — Axial rotation"},
    {"name": "joint4", "child": "Link4", "urdf_axis": (0, 1, 0),
     "desc": "Elbow Pitch — Elbow bend"},
    {"name": "joint5", "child": "Link5", "urdf_axis": (0, 0, 1),
     "desc": "Forearm Roll — Axial rotation"},
    {"name": "joint6", "child": "Link6", "urdf_axis": (1, 0, 0),
     "desc": "Wrist Pitch — Wrist bend"},
    {"name": "joint7", "child": "Link7", "urdf_axis": (0, -1, 0),
     "desc": "Wrist Roll — End-effector rotation"},
]

PLM = {
    "OpenArm":     ("OA-ASSY-001", "Assembly",               "OpenArm 7-DOF Robotic Arm Assembly"),
    "Link0":       ("OA-BASE-001", "Structural/MountingBase", "Base Mount — Shoulder Housing"),
    "Link1":       ("OA-LNK-001",  "Structural/ArmLink",     "Shoulder Link"),
    "Link2":       ("OA-LNK-002",  "Structural/ArmLink",     "Upper Arm Link"),
    "Link3":       ("OA-LNK-003",  "Structural/ArmLink",     "Forearm Upper Link"),
    "Link4":       ("OA-LNK-004",  "Structural/ArmLink",     "Forearm Lower Link"),
    "Link5":       ("OA-LNK-005",  "Structural/ArmLink",     "Wrist Upper Link"),
    "Link6":       ("OA-LNK-006",  "Structural/ArmLink",     "Wrist Lower Link"),
    "Link7":       ("OA-LNK-007",  "Structural/Flange",      "Tool Flange — End Effector Mount"),
    "EndEffector": ("OA-EEF-001",  "Tooling/EndEffector",    "OpenArm Hand — 2-Finger Gripper"),
}
for j in JOINTS:
    n = j["name"]
    idx = n.replace("joint", "")
    PLM[n] = (f"OA-JNT-{idx.zfill(3)}", "Actuator/RotaryJoint", j["desc"])

COLORS = {
    "Link0":        (0.22, 0.22, 0.24),
    "Link1":        (0.58, 0.60, 0.63),
    "Link2":        (0.58, 0.60, 0.63),
    "Link3":        (0.53, 0.55, 0.58),
    "Link4":        (0.53, 0.55, 0.58),
    "Link5":        (0.48, 0.50, 0.53),
    "Link6":        (0.48, 0.50, 0.53),
    "Link7":        (0.48, 0.50, 0.53),
    "EndEffector":  (0.22, 0.22, 0.24),
}


# ─── OpenArm-specific helpers ────────────────────────────────

def classify_object(obj):
    """Classify a STEP object into a link group by Z-center position."""
    if not hasattr(obj, "Shape") or obj.Shape.isNull():
        return None
    bb = obj.Shape.BoundBox
    zc = (bb.ZMin + bb.ZMax) / 2.0

    if zc < 62.5:    return "Link0"
    elif zc < 122.5: return "Link1"
    elif zc < 189.0: return "Link2"
    elif zc < 342.5: return "Link3"
    elif zc < 438.0: return "Link4"
    elif zc < 558.5: return "Link5"
    elif zc < 615.0: return "Link6"
    elif zc < 655.0: return "Link7"
    else:            return "EndEffector"


def urdf_to_usd_pos(x_m, y_m, z_m):
    """Convert URDF meters to USD cm, Z-up → Y-up."""
    return (x_m * 100.0, z_m * 100.0, -y_m * 100.0)


def add_plm(prim, name, extra=None):
    """Add PLM metadata to a prim."""
    pn, cls, desc = PLM.get(name, ("OA-XXX-000", "Unknown", name))
    prim.CreateAttribute("plm:part_number", Sdf.ValueTypeNames.String).Set(pn)
    prim.CreateAttribute("plm:classification", Sdf.ValueTypeNames.String).Set(cls)
    prim.CreateAttribute("plm:description", Sdf.ValueTypeNames.String).Set(desc)
    prim.CreateAttribute("plm:revision", Sdf.ValueTypeNames.String).Set("A")
    prim.CreateAttribute("plm:lifecycle_state", Sdf.ValueTypeNames.String).Set("Released")
    prim.CreateAttribute("plm:anomaly_state", Sdf.ValueTypeNames.String).Set("Normal")
    prim.CreateAttribute("plm:aras_item_id", Sdf.ValueTypeNames.String).Set("")
    if extra:
        for k, v in extra.items():
            if isinstance(v, float):
                prim.CreateAttribute(f"plm:{k}", Sdf.ValueTypeNames.Float).Set(v)
            elif isinstance(v, str):
                prim.CreateAttribute(f"plm:{k}", Sdf.ValueTypeNames.String).Set(v)


def add_variant_set(prim):
    """Add operationalState VariantSet."""
    vs = prim.GetVariantSets().AddVariantSet("operationalState")
    for state, anomaly, lifecycle in [
        ("normal", "Normal", "Released"),
        ("degraded", "Degraded", "In Work"),
        ("fault", "Fault", "In Work"),
    ]:
        vs.AddVariant(state)
        vs.SetVariantSelection(state)
        with vs.GetVariantEditContext():
            prim.CreateAttribute("plm:anomaly_state",
                                 Sdf.ValueTypeNames.String).Set(anomaly)
            prim.CreateAttribute("plm:lifecycle_state",
                                 Sdf.ValueTypeNames.String).Set(lifecycle)
    vs.SetVariantSelection("normal")


# ─── Main build ──────────────────────────────────────────────

def build():
    os.makedirs(ASSETS_DIR, exist_ok=True)

    # Load URDF kinematics configs
    with open(os.path.join(ARM_CONFIG, "kinematics.yaml")) as f:
        kinematics = yaml.safe_load(f)
    with open(os.path.join(ARM_CONFIG, "joint_limits.yaml")) as f:
        joint_limits = yaml.safe_load(f)

    # ── Step 1: Import STEP using step2usd ──
    print(f"Importing STEP: {os.path.basename(STEP_FILE)} ...")
    objects = import_step(STEP_FILE)
    print(f"  {len(objects)} solids loaded")

    # ── Step 2: Classify into link groups (OpenArm-specific) ──
    print("\nClassifying parts by arm link...")
    groups = {}
    for obj in objects:
        group = classify_object(obj)
        if group:
            groups.setdefault(group, []).append(obj)

    for g in sorted(groups.keys()):
        print(f"  {g}: {len(groups[g])} parts")

    # ── Step 3: Compute cumulative joint origins (mm) ──
    cumulative_origins = {"Link0": (0.0, 0.0, 0.0)}
    cx, cy, cz = 0.0, 0.0, 0.0
    for i in range(1, 8):
        k = kinematics[f"joint{i}"]["kinematic"]
        cx += k["x"] * 1000.0
        cy += k["y"] * 1000.0
        cz += k["z"] * 1000.0
        cumulative_origins[f"Link{i}"] = (cx, cy, cz)
    cumulative_origins["EndEffector"] = cumulative_origins["Link7"]

    # ── Step 4: Tessellate each group → .usdc using step2usd ──
    print("\nTessellating and writing mesh assets...")
    mesh_assets = {}

    for group_name, group_objects in sorted(groups.items()):
        color = COLORS.get(group_name, (0.6, 0.62, 0.65))
        origin = cumulative_origins.get(group_name, (0, 0, 0))

        # Tessellate with step2usd (returns raw STEP coords)
        verts, face_indices, num_tris = tessellate_objects(
            group_objects, origin=origin)

        if num_tris == 0:
            print(f"  {group_name}: SKIPPED (no geometry)")
            continue

        # Transform coords with step2usd
        verts = CT.vertices(verts)

        # Write mesh asset with step2usd
        usdc_name = group_name.lower().replace("_", "")
        usdc_path = os.path.join(ASSETS_DIR, f"{usdc_name}.usdc")
        write_mesh(verts, face_indices, num_tris, usdc_path,
                   prim_name=group_name, color=color,
                   meters_per_unit=CT.usd_meters_per_unit,
                   up_axis=CT.usd_up_axis)

        rel_path = os.path.relpath(usdc_path, PROJECT_DIR)
        mesh_assets[group_name] = rel_path
        print(f"  {group_name}: {len(group_objects)} parts → "
              f"{len(verts)} verts, {num_tris} tris → {rel_path}")

    # ── Step 5: Build main scene (OpenArm-specific hierarchy) ──
    print("\nBuilding main USD scene...")
    for f in [OUTPUT_USDA, OUTPUT_USDC]:
        if os.path.exists(f):
            os.remove(f)

    stage = Usd.Stage.CreateNew(OUTPUT_USDA)
    stage.SetMetadata("metersPerUnit", 0.01)
    stage.SetMetadata("upAxis", UsdGeom.Tokens.y)
    stage.SetMetadata("comment",
        "OpenArm 7-DOF Robotic Arm | STEP CAD Geometry → USD\n"
        "Source: enactic/openarm_hardware STEP assembly + URDF kinematics\n"
        "Built with step2usd (https://github.com/sudarshansrinath/step2usd)")

    # Root assembly
    root_path = "/OpenArm"
    root = UsdGeom.Xform.Define(stage, root_path)
    root_prim = root.GetPrim()
    Usd.ModelAPI(root_prim).SetKind(Kind.Tokens.assembly)
    stage.SetDefaultPrim(root_prim)
    add_plm(root_prim, "OpenArm")

    # Link0 (base)
    link0_path = f"{root_path}/Link0"
    link0 = UsdGeom.Xform.Define(stage, link0_path)
    link0_prim = link0.GetPrim()
    Usd.ModelAPI(link0_prim).SetKind(Kind.Tokens.component)
    add_plm(link0_prim, "Link0")

    if "Link0" in mesh_assets:
        geo_path = f"{link0_path}/Geometry"
        geo_prim = stage.DefinePrim(geo_path)
        geo_prim.GetReferences().AddReference(
            assetPath=f"./{mesh_assets['Link0']}", primPath="/Link0")

    # Build joint-link chain
    parent_link_path = link0_path

    for jdef in JOINTS:
        jname = jdef["name"]
        child_name = jdef["child"]

        k = kinematics[jname]["kinematic"]
        jx, jy, jz = urdf_to_usd_pos(k["x"], k["y"], k["z"])

        ax = jdef["urdf_axis"]
        usd_axis = (ax[0], ax[2], -ax[1])

        lim = joint_limits[jname]["limit"]
        lower_deg = lim["lower"] * 180.0 / math.pi
        upper_deg = lim["upper"] * 180.0 / math.pi

        # Joint prim
        joint_path = f"{parent_link_path}/{jname}"
        joint_xform = UsdGeom.Xform.Define(stage, joint_path)
        joint_prim = joint_xform.GetPrim()
        Usd.ModelAPI(joint_prim).SetKind(Kind.Tokens.component)

        joint_xform.AddTranslateOp().Set(Gf.Vec3d(jx, jy, jz))
        joint_xform.AddRotateXYZOp()

        add_plm(joint_prim, jname, {
            "joint_axis": f"({usd_axis[0]}, {usd_axis[1]}, {usd_axis[2]})",
            "joint_lower_limit_deg": float(f"{lower_deg:.2f}"),
            "joint_upper_limit_deg": float(f"{upper_deg:.2f}"),
            "joint_effort_limit": float(lim["effort"]),
            "joint_velocity_limit": float(lim["velocity"]),
        })
        add_variant_set(joint_prim)

        # Child link prim
        link_path = f"{joint_path}/{child_name}"
        link_xform = UsdGeom.Xform.Define(stage, link_path)
        link_prim = link_xform.GetPrim()
        Usd.ModelAPI(link_prim).SetKind(Kind.Tokens.component)
        add_plm(link_prim, child_name)

        if child_name in mesh_assets:
            geo_path = f"{link_path}/Geometry"
            geo_prim = stage.DefinePrim(geo_path)
            geo_prim.GetReferences().AddReference(
                assetPath=f"./{mesh_assets[child_name]}",
                primPath=f"/{child_name}")

            override_geo = stage.OverridePrim(f"{geo_path}/Geo")
            pa = UsdGeom.PrimvarsAPI(override_geo)
            cpv = pa.CreatePrimvar("displayColor",
                                   Sdf.ValueTypeNames.Color3fArray,
                                   UsdGeom.Tokens.constant)
            cpv.Set(Vt.Vec3fArray([Gf.Vec3f(
                *COLORS.get(child_name, (0.6, 0.62, 0.65)))]))

        parent_link_path = link_path

    # EndEffector
    if "EndEffector" in mesh_assets:
        ee_path = f"{parent_link_path}/EndEffector"
        ee_xform = UsdGeom.Xform.Define(stage, ee_path)
        ee_prim = ee_xform.GetPrim()
        Usd.ModelAPI(ee_prim).SetKind(Kind.Tokens.component)
        add_plm(ee_prim, "EndEffector")

        geo_path = f"{ee_path}/Geometry"
        geo_prim = stage.DefinePrim(geo_path)
        geo_prim.GetReferences().AddReference(
            assetPath=f"./{mesh_assets['EndEffector']}",
            primPath="/EndEffector")

    # Save
    stage.GetRootLayer().Save()
    print(f"\nSaved: {OUTPUT_USDA}")
    stage.Export(OUTPUT_USDC)
    print(f"Saved: {OUTPUT_USDC}")

    print(f"\n{'='*60}")
    print("OpenArm USD Scene — Built with step2usd")
    print(f"{'='*60}")
    print(f"  Mesh assets:  {len(mesh_assets)} .usdc files")
    print(f"  Joints:       7 revolute")
    print(f"  PLM metadata: plm: namespace on all prims")
    print(f"  VariantSets:  operationalState on all joints")


if __name__ == "__main__":
    build()
