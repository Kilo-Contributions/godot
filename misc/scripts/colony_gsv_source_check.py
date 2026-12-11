#!/usr/bin/env python3
"""Bounded source-integrity contract for the colony Godot fork.

This proves pinned source identity and selected engine defaults the fleet relies on.
It does not compile Godot, launch a project, qualify a GPU, or authorize promotion.
"""
from __future__ import annotations
import json
import re
from pathlib import Path

SCHEMA="colony.godot-source-contract/v1"

def fail(label, detail):
    raise AssertionError(f"{label}: {detail}")

def main():
    root=Path(__file__).resolve().parents[2]
    required=[
        root/"version.py",
        root/"main"/"main.cpp",
        root/"SConstruct",
        root/"modules"/"jolt_physics"/"jolt_project_settings.cpp",
    ]
    missing=[str(p.relative_to(root)) for p in required if not p.is_file()]
    if missing: fail("required files missing", missing)

    version=(root/"version.py").read_text(encoding="utf-8")
    expected={
        "major":"4",
        "minor":"7",
        "patch":"1",
        "status":'"stable"',
    }
    for key,value in expected.items():
        if not re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*{re.escape(value)}\s*$",version):
            fail("version pin", f"{key} != {value}")

    jolt=(root/"modules"/"jolt_physics"/"jolt_project_settings.cpp").read_text(encoding="utf-8")
    defaults={
        "physics/jolt_physics_3d/simulation/velocity_steps":10,
        "physics/jolt_physics_3d/simulation/position_steps":2,
    }
    for setting,value in defaults.items():
        pattern=rf'GLOBAL_DEF\(PropertyInfo\([^\n]*"{re.escape(setting)}"[^\n]*\),\s*{value}\);'
        if not re.search(pattern,jolt):
            fail("jolt default", f"{setting} != {value}")

    main_cpp=(root/"main"/"main.cpp").read_text(encoding="utf-8")
    anchors=[
        "initialize_physics()",
        "get_current_rendering_method()",
        "get_current_rendering_driver_name()",
    ]
    for anchor in anchors:
        if anchor not in main_cpp:
            fail("engine source anchor", anchor)

    receipt={
        "schema":SCHEMA,
        "godot":{"major":4,"minor":7,"patch":1,"status":"stable"},
        "jolt_defaults":{"velocity_steps":10,"position_steps":2},
        "source_anchors":anchors,
        "promotion_authority":False,
        "proof_scope":"pinned_source_identity_and_selected_defaults_only",
        "unverified":[
            "compilation","binary_identity","runtime_renderer","gpu_device",
            "project_import","gameplay","performance","visual_quality"
        ],
    }
    print("GODOT_COLONY_SOURCE_CONTRACT_OK "+json.dumps(receipt,sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
