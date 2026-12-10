"""Native regression runner for the colony saved-scene inspector.

Run with host Python: python test_colony_scene_inspect.py --engine /absolute/godot
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True, type=Path)
    parser.add_argument("--slot", type=Path, help="Windows colony single-flight godot_slot.ps1")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Do not run regression fixtures with Python optimization")
    engine = args.engine.resolve(strict=True)
    slot = args.slot.resolve(strict=True) if args.slot else None
    if os.name == "nt" and slot is None:
        parser.error("Windows colony runs require --slot")
    script = Path(__file__).with_name("colony_scene_inspect.gd").resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="colony-scene-test-") as tmp:
        root = Path(tmp)
        project = root / "project"
        project.mkdir()
        (project / "project.godot").write_text(
            '[application]\nconfig/name="ColonyFixture"\n'
            '[rendering]\nrenderer/rendering_method="gl_compatibility"\n', encoding="utf-8"
        )
        (project / "child.tscn").write_text(
            '[gd_scene format=3]\n[node name="Prop" type="Node3D"]\n', encoding="utf-8"
        )
        (project / "handler.gd").write_text(
            'extends Node3D\nfunc on_press():\n\tpass\n', encoding="utf-8"
        )
        source = project / "main.tscn"
        source.write_text(
            '[gd_scene load_steps=3 format=3]\n'
            '[ext_resource type="PackedScene" path="res://child.tscn" id="1"]\n'
            '[ext_resource type="Script" path="res://handler.gd" id="2"]\n'
            '[node name="Main" type="Node3D"]\nscript = ExtResource("2")\n'
            '[node name="Prop" parent="." instance=ExtResource("1")]\n'
            '[node name="Button" type="Button" parent="."]\n'
            '[connection signal="pressed" from="Button" to="." method="on_press"]\n',
            encoding="utf-8",
        )

        def run(scene, output, expected):
            cmd = [str(engine), "--headless", "--audio-driver", "Dummy",
                   "--path", str(project), "--script", str(script),
                   "--", scene, str(output)]
            if slot:
                cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(slot),
                       "-Exe", str(engine), "-WaitMin", "0.25", "-TimeoutMin", "1",
                       "-ArgLine", " " + subprocess.list2cmdline(cmd[1:])]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=100)
            if result.returncode != expected:
                raise AssertionError((cmd, result.returncode, result.stdout, result.stderr))
            return result

        def read_report(output):
            return json.loads(output.read_text(encoding="utf-8"))

        output = root / "report.json"
        run("res://main.tscn", output, 0)
        report = read_report(output)
        assert report["schema"] == "colony.godot.scene-inspection.v1"
        assert report["node_count"] == 3 and report["connection_count"] == 1
        assert report["dependency_count"] == 2 and not report["truncated"]
        assert report["nodes"][0]["script"] == "res://handler.gd"
        assert report["nodes"][1]["instance"] == "res://child.tscn"
        assert report["connections"][0]["method"] == "on_press"
        assert report["scene_file_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
        assert report["runtime_proof"] is False
        assert report["source_unchanged"] is True
        print("PASS rich scene", flush=True)
        repeat = root / "repeat.json"
        run("res://main.tscn", repeat, 0)
        assert read_report(repeat) == report
        print("PASS deterministic repeat", flush=True)

        missing = root / "missing.json"
        run("res://missing.tscn", missing, 1)
        assert not missing.exists()
        print("PASS missing scene", flush=True)

        before = output.read_bytes()
        run("res://main.tscn", output, 2)
        assert output.read_bytes() == before
        print("PASS existing output preserved", flush=True)

        large = project / "large.tscn"
        large.write_text(
            '[gd_scene format=3]\n[node name="Root" type="Node"]\n'
            + ''.join(f'[node name="N{i}" type="Node" parent="."]\n' for i in range(2000)),
            encoding="utf-8",
        )
        large_output = root / "large.json"
        run("res://large.tscn", large_output, 1)
        large_report = read_report(large_output)
        assert large_report["node_count"] == 2001 and len(large_report["nodes"]) == 2000
        assert large_report["truncated"] and large_report["node_types"]["Node"] == 2001
        print("PASS truncated scene", flush=True)

        grouped = project / "grouped.tscn"
        grouped.write_text(
            '[gd_scene format=3]\n[node name="Root" type="Node" groups=['
            + ', '.join(json.dumps(f"g{i}") for i in range(65)) + ']]\n',
            encoding="utf-8")
        grouped_output = root / "groups.json"
        run("res://grouped.tscn", grouped_output, 1)
        groups = read_report(grouped_output)
        assert groups["truncated"] and groups["nodes"][0]["group_count"] == 65
        assert len(groups["nodes"][0]["groups"]) == 64
        print("PASS group truncation", flush=True)

        derived = project / "derived.tscn"
        derived.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="PackedScene" path="res://child.tscn" id="1"]\n'
            '[node name="Derived" instance=ExtResource("1")]\n'
            '[node name="Added" type="Node3D" parent="."]\n', encoding="utf-8")
        derived_output = root / "derived.json"
        run("res://derived.tscn", derived_output, 0)
        derived_report = read_report(derived_output)
        assert derived_report["base_scene"] == "res://child.tscn"
        assert derived_report["runtime_proof"] is False
        print("PASS inherited scene", flush=True)

        # Cache-poison regression: preload the old scene in an autoload, then
        # rewrite the saved source before the inspector loads it. The report
        # must describe the fresh file rather than ResourceLoader's stale cache.
        cached = project / "cached.tscn"
        cached.write_text(
            '[gd_scene format=3]\n[node name="OldRoot" type="Node"]\n',
            encoding="utf-8",
        )
        (project / "cache_poison.gd").write_text(
            'extends Node\n'
            'const OLD = preload("res://cached.tscn")\n'
            'func _init():\n'
            '\tvar f=FileAccess.open("res://cached.tscn",FileAccess.WRITE)\n'
            '\tf.store_string("[gd_scene format=3]\\n[node name=\\\"FreshRoot\\\" type=\\\"Node3D\\\"]\\n[node name=\\\"FreshChild\\\" type=\\\"Camera3D\\\" parent=\\\".\\\"]\\n")\n'
            '\tf.close()\n',
            encoding="utf-8",
        )
        project_file = project / "project.godot"
        project_file.write_text(
            project_file.read_text(encoding="utf-8")
            + '\n[autoload]\nCachePoison="*res://cache_poison.gd"\n',
            encoding="utf-8",
        )
        cache_output = root / "cache.json"
        run("res://cached.tscn", cache_output, 0)
        cache_report = read_report(cache_output)
        assert cache_report["node_count"] == 2
        assert cache_report["nodes"][0]["path"] == "FreshRoot"
        assert cache_report["nodes"][0]["type"] == "Node3D"
        assert cache_report["nodes"][1]["path"] == "FreshRoot/FreshChild"
        assert cache_report["nodes"][1]["type"] == "Camera3D"
        assert cache_report["scene_file_sha256"] == hashlib.sha256(cached.read_bytes()).hexdigest()
        print("PASS cache bypass", flush=True)

        print(json.dumps({"engine": report["engine"],
                          "inspector_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
                          "rich_report_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}))
    print("8/8 native scene inspection cases passed", flush=True)


if __name__ == "__main__":
    main()
