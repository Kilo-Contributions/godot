"""Native regression runner for the colony saved-scene inspector.

Run with host Python: python test_colony_scene_inspect.py --engine /absolute/godot
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True, type=Path)
    args = parser.parse_args()
    engine = args.engine.resolve(strict=True)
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
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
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
        print("PASS rich scene")

        missing = root / "missing.json"
        run("res://missing.tscn", missing, 1)
        assert not missing.exists()
        print("PASS missing scene")

        before = output.read_bytes()
        run("res://main.tscn", output, 2)
        assert output.read_bytes() == before
        print("PASS existing output preserved")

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
        print("PASS truncated scene")
    print("4/4 native scene inspection cases passed")


if __name__ == "__main__":
    main()
