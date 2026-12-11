"""Native regression runner for colony live-scene runtime inspection."""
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
    inspector = Path(__file__).with_name("colony_runtime_inspect.gd").resolve(strict=True)

    with tempfile.TemporaryDirectory(prefix="colony-runtime-test-") as tmp:
        root = Path(tmp)
        project = root / "project"
        project.mkdir()
        (project / "project.godot").write_text(
            '[application]\nconfig/name="RuntimeFixture"\n'
            '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'
            'occlusion_culling/use_occlusion_culling=false\n'
            'occlusion_culling/use_occlusion_culling.linuxbsd=true\n'
            'occlusion_culling/use_occlusion_culling.windows=true\n'
            'occlusion_culling/use_occlusion_culling.macos=true\n',
            encoding="utf-8",
        )
        fixture = project / "fixture.gd"
        fixture.write_text(
            '''extends Node3D
func _ready():
 var cam=Camera3D.new();cam.name="RuntimeCamera";add_child(cam)
 var light=DirectionalLight3D.new();light.name="RuntimeSun";add_child(light)
 var body=StaticBody3D.new();body.name="RuntimeBody";add_child(body)
 var shape=CollisionShape3D.new();var box=BoxShape3D.new();box.size=Vector3(2,1,2);shape.shape=box;body.add_child(shape)
 var mesh_node=MeshInstance3D.new();var mesh=BoxMesh.new();mesh.size=Vector3(2,1,2);mesh_node.mesh=mesh;body.add_child(mesh_node)
 var area=Area3D.new();area.name="RuntimeArea";add_child(area)
 var area_shape=CollisionShape3D.new();var sphere=SphereShape3D.new();sphere.radius=1.0;area_shape.shape=sphere;area.add_child(area_shape)
 var multi_node=MultiMeshInstance3D.new();multi_node.name="RuntimeMulti";var multi=MultiMesh.new();multi.transform_format=MultiMesh.TRANSFORM_3D;multi.mesh=BoxMesh.new();multi.instance_count=5;multi.visible_instance_count=3;multi.custom_aabb=AABB(Vector3(-4,-1,-4),Vector3(8,4,8));multi_node.multimesh=multi;multi_node.visibility_range_begin=40.0;multi_node.visibility_range_end=125.0;multi_node.visibility_range_begin_margin=7.0;multi_node.visibility_range_end_margin=12.0;multi_node.visibility_range_fade_mode=GeometryInstance3D.VISIBILITY_RANGE_FADE_DISABLED;add_child(multi_node)
 var near_only=MeshInstance3D.new();near_only.name="NearOnly";near_only.mesh=BoxMesh.new();near_only.visibility_range_end=80.0;add_child(near_only)
 var far_only=MeshInstance3D.new();far_only.name="FarOnly";far_only.mesh=BoxMesh.new();far_only.visibility_range_begin=70.0;far_only.visibility_range_begin_margin=5.0;add_child(far_only)
 var particles=GPUParticles3D.new();particles.name="RuntimeParticles";particles.amount=8;add_child(particles)
 var anim=AnimationPlayer.new();anim.name="RuntimeAnimation";add_child(anim)
 var anim_tree=AnimationTree.new();anim_tree.name="RuntimeAnimationTree";add_child(anim_tree)
 var audio=AudioStreamPlayer3D.new();audio.name="RuntimeAudio";add_child(audio)
 var nav_link=NavigationLink3D.new();nav_link.name="RuntimeLink";add_child(nav_link)
 var occ=OccluderInstance3D.new();occ.name="RuntimeOccluder";add_child(occ)
 var decal=Decal.new();decal.name="RuntimeDecal";add_child(decal)
 var probe=ReflectionProbe.new();probe.name="RuntimeProbe";add_child(probe)
 var fog=FogVolume.new();fog.name="RuntimeFog";add_child(fog)
 var env_node=WorldEnvironment.new();env_node.name="RuntimeEnvironment";var env=Environment.new();env.ssao_enabled=true;env_node.environment=env;add_child(env_node)
''',
            encoding="utf-8",
        )
        scene = project / "main.tscn"
        scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://fixture.gd" id="1"]\n'
            '[node name="RuntimeRoot" type="Node3D"]\n'
            'script = ExtResource("1")\n',
            encoding="utf-8",
        )

        def run(scene_arg, output, warmup="3", expected=0):
            cmd = [
                str(engine), "--headless", "--fixed-fps", "60",
                "--rendering-method", "gl_compatibility",
                "--audio-driver", "Dummy",
                "--path", str(project),
                "--script", str(inspector),
                "--", scene_arg, str(output), str(warmup),
            ]
            if slot:
                cmd = [
                    "powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(slot),
                    "-Exe", str(engine), "-WaitMin", "0.25", "-TimeoutMin", "1",
                    "-ArgLine", " " + subprocess.list2cmdline(cmd[1:]),
                ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=100)
            if result.returncode != expected:
                raise AssertionError((cmd, result.returncode, result.stdout, result.stderr))
            return result

        output = root / "runtime.json"
        run("res://main.tscn", output, expected=0)
        report = json.loads(output.read_text(encoding="utf-8"))
        assert report["schema"] == "colony.godot.runtime-inspection.v1"
        assert report["scope"] == "instantiated_scene_after_bounded_warmup"
        assert report["runtime_proof"] is True
        assert report["source_unchanged"] is True
        assert report["scene_file_sha256"] == hashlib.sha256(scene.read_bytes()).hexdigest()
        assert report["warmup_frames_requested"] == 3
        assert report["process_frames_elapsed"] >= 3
        assert report["scene_nodes_traversed"] >= 11
        assert report["categories"]["mesh_instances"] >= 1
        assert report["categories"]["geometry_instances_3d"] >= 4
        assert report["categories"]["visibility_ranged_geometry_3d"] == 3
        assert report["categories"]["visibility_range_bounded"] == 1
        assert report["categories"]["visibility_range_begin_only"] == 1
        assert report["categories"]["visibility_range_end_only"] == 1
        assert report["categories"]["visibility_range_with_margin"] == 2
        assert report["categories"]["visibility_range_invalid"] == 0
        assert report["categories"]["multimesh_nodes"] == 1
        assert report["categories"]["multimesh_capacity"] == 5
        assert report["categories"]["multimesh_visible"] == 3
        assert report["categories"]["multimesh_custom_aabb"] == 1
        assert len(report["visibility_profiles"]) == 3
        assert report["visibility_profiles_truncated"] is False
        profiles = {row["path"]: row for row in report["visibility_profiles"]}
        vis = profiles["RuntimeMulti"]
        assert vis["type"] == "MultiMeshInstance3D"
        assert vis["begin"] == 40.0 and vis["end"] == 125.0
        assert vis["begin_margin"] == 7.0 and vis["end_margin"] == 12.0
        assert vis["fade_mode"] == 0
        assert profiles["NearOnly"]["begin"] == 0.0 and profiles["NearOnly"]["end"] == 80.0
        assert profiles["FarOnly"]["begin"] == 70.0 and profiles["FarOnly"]["end"] == 0.0\n        assert profiles["NearOnly"]["cold_end_activation"] == 80.0\n        assert profiles["FarOnly"]["cold_begin_activation"] == 75.0\n        assert report["categories"]["visibility_cold_gap_pairs"] == 0
        assert report["categories"]["lights_3d"] == 1
        assert report["categories"]["cameras_3d"] == 1
        assert report["categories"]["gpu_particles_3d"] == 1
        assert report["categories"]["physics_bodies_3d"] == 1
        assert report["categories"]["physics_bodies_with_collision_3d"] == 1
        assert report["categories"]["static_bodies_3d"] == 1
        assert report["categories"]["character_bodies_3d"] == 0
        assert report["categories"]["rigid_bodies_3d"] == 0
        assert report["categories"]["collision_objects_3d"] == 2
        assert report["categories"]["collision_shapes_3d"] == 2
        assert report["categories"]["areas_3d"] == 1
        assert report["categories"]["animation_players"] == 1
        assert report["categories"]["animation_trees"] == 1
        assert report["categories"]["navigation_links_3d"] == 1
        assert report["categories"]["audio_stream_players_3d"] == 1
        assert report["categories"]["world_environments"] == 1
        assert report["categories"]["occluders_3d"] == 1
        assert report["categories"]["decals_3d"] == 1
        assert report["categories"]["reflection_probes"] == 1
        assert report["categories"]["fog_volumes"] == 1
        assert len(report["environment_features"]) == 1
        assert report["environment_features"][0]["ssao"] is True
        assert report["script_instances"]["res://fixture.gd"] == 1
        assert report["rendering_method"] == "gl_compatibility"
        assert report["project_capabilities"]["occlusion_culling_enabled"] is True
        assert report["capability_diagnostics"] == []
        assert report["capability_summary"]["warnings"] == 0
        assert report["capability_summary"]["info"] == 0
        assert report["capability_summary"]["attention_required"] is False
        assert report["capability_summary"]["promotion_authority"] is False
        assert report["capability_summary"]["scope"] == "bounded_structural_and_engine_capability_diagnostics_only"
        assert report["display_server"].lower() == "headless"
        assert report["frames_drawn"] == 0
        assert report["performance"]["render_metrics_meaningful"] is False
        assert not report["traversal_truncated"]
        print("PASS live runtime census", flush=True)

        before = output.read_bytes()
        run("res://main.tscn", output, expected=2)
        assert output.read_bytes() == before
        print("PASS output preservation", flush=True)

        missing = root / "missing.json"
        run("res://missing.tscn", missing, expected=1)
        assert not missing.exists()
        print("PASS missing scene", flush=True)

        bad_warmup = root / "bad-warmup.json"
        run("res://main.tscn", bad_warmup, warmup="601", expected=2)
        assert not bad_warmup.exists()
        print("PASS warmup bound", flush=True)

        self_free_script = project / "self_free.gd"
        self_free_script.write_text(
            'extends Node\nfunc _ready():\n queue_free()\n',
            encoding="utf-8",
        )
        self_free_scene = project / "self_free.tscn"
        self_free_scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://self_free.gd" id="1"]\n'
            '[node name="SelfFree" type="Node"]\nscript = ExtResource("1")\n',
            encoding="utf-8",
        )
        self_free_output = root / "self-free.json"
        self_free_run = run("res://self_free.tscn", self_free_output, warmup="1", expected=1)
        assert not self_free_output.exists()
        assert "Scene instance disappeared during warmup" in (self_free_run.stdout + self_free_run.stderr)
        print("PASS self-freeing scene fails closed", flush=True)

        # More than the path-sample cap remains a valid full census.
        large_script = project / "large.gd"
        large_script.write_text(
            'extends Node\nfunc _ready():\n for i in range(2005):\n  var n=Node.new();n.name="N%d"%i;add_child(n)\n',
            encoding="utf-8",
        )
        large_scene = project / "large.tscn"
        large_scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://large.gd" id="1"]\n'
            '[node name="Large" type="Node"]\nscript = ExtResource("1")\n',
            encoding="utf-8",
        )
        large_output = root / "large.json"
        run("res://large.tscn", large_output, warmup="1", expected=0)
        large = json.loads(large_output.read_text(encoding="utf-8"))
        assert large["scene_nodes_traversed"] == 2006
        assert large["sample_truncated"] is True
        assert large["traversal_truncated"] is False
        assert len(large["sample_nodes"]) == 2000
        codes = {row["code"] for row in large["capability_diagnostics"]}
        assert "occlusion_enabled_without_occluders" in codes
        assert "scene_without_camera" in codes
        assert "scene_without_environment_context" in codes
        assert large["capability_summary"]["warnings"] >= 1
        assert large["capability_summary"]["info"] >= 2
        assert large["capability_summary"]["attention_required"] is True
        assert large["capability_summary"]["promotion_authority"] is False
        print("PASS sample cap and capability-gap diagnosis", flush=True)

        # CollisionPolygon3D contributes real shape-owner geometry and must not
        # trigger a false "physics body without collision" warning.
        polygon_script = project / "polygon_body.gd"
        polygon_script.write_text(
            'extends Node3D\nfunc _ready():\n'
            ' var body=StaticBody3D.new();body.name="PolygonBody";add_child(body)\n'
            ' var poly=CollisionPolygon3D.new();'
            'poly.polygon=PackedVector2Array([Vector2(-1,-1),Vector2(1,-1),Vector2(1,1),Vector2(-1,1)]);'
            'poly.depth=1.0;body.add_child(poly)\n'
            ' var cam=Camera3D.new();cam.name="Camera";add_child(cam)\n'
            ' var env_node=WorldEnvironment.new();env_node.environment=Environment.new();add_child(env_node)\n',
            encoding="utf-8",
        )
        polygon_scene = project / "polygon_body.tscn"
        polygon_scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://polygon_body.gd" id="1"]\n'
            '[node name="PolygonFixture" type="Node3D"]\nscript = ExtResource("1")\n',
            encoding="utf-8",
        )
        polygon_output = root / "polygon-body.json"
        run("res://polygon_body.tscn", polygon_output, warmup="2", expected=0)
        polygon = json.loads(polygon_output.read_text(encoding="utf-8"))
        assert polygon["categories"]["physics_bodies_3d"] == 1
        assert polygon["categories"]["physics_bodies_with_collision_3d"] == 1
        assert polygon["categories"]["collision_polygons_3d"] == 1
        assert "physics_bodies_without_collision_shapes" not in {
            row["code"] for row in polygon["capability_diagnostics"]
        }
        print("PASS CollisionPolygon3D shape-owner readiness", flush=True)

        # Camera-local environments are valid presentation context and must be
        # included even when no WorldEnvironment node exists.
        camera_env_script = project / "camera_env.gd"
        camera_env_script.write_text(
            'extends Node3D\nfunc _ready():\n'
            ' var cam=Camera3D.new();cam.name="CameraEnvironment";'
            'var env=Environment.new();env.glow_enabled=true;cam.environment=env;add_child(cam)\n',
            encoding="utf-8",
        )
        camera_env_scene = project / "camera_env.tscn"
        camera_env_scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://camera_env.gd" id="1"]\n'
            '[node name="CameraEnvironmentFixture" type="Node3D"]\nscript = ExtResource("1")\n',
            encoding="utf-8",
        )
        camera_env_output = root / "camera-env.json"
        run("res://camera_env.tscn", camera_env_output, warmup="2", expected=0)
        camera_env = json.loads(camera_env_output.read_text(encoding="utf-8"))
        assert camera_env["categories"]["world_environments"] == 0
        assert camera_env["categories"]["camera_environments"] == 1
        assert len(camera_env["environment_features"]) == 1
        assert camera_env["environment_features"][0]["source"] == "Camera3D"
        assert "scene_without_environment_context" not in {
            row["code"] for row in camera_env["capability_diagnostics"]
        }
        print("PASS Camera3D environment context", flush=True)

        # Godot's unset visibility state applies margins inward. A nominal
        # near/far overlap can therefore still contain a cold-start hole.
        bad_hlod_script = project / "bad_hlod.gd"
        bad_hlod_script.write_text(
            'extends Node3D\nfunc _ready():\n'
            ' var habitat=Node3D.new();habitat.name="Habitat";add_child(habitat)\n'
            ' var near=MeshInstance3D.new();near.name="Near";near.mesh=BoxMesh.new();'
            'near.visibility_range_end=34.0;near.visibility_range_end_margin=5.0;habitat.add_child(near)\n'
            ' var far=MeshInstance3D.new();far.name="Far";far.mesh=BoxMesh.new();'
            'far.visibility_range_begin=30.0;far.visibility_range_begin_margin=5.0;habitat.add_child(far)\n'
            ' var cam=Camera3D.new();cam.name="Camera";add_child(cam)\n'
            ' var occ=OccluderInstance3D.new();occ.name="Occluder";add_child(occ)\n'
            ' var env_node=WorldEnvironment.new();env_node.environment=Environment.new();add_child(env_node)\n',
            encoding="utf-8",
        )
        bad_hlod_scene = project / "bad_hlod.tscn"
        bad_hlod_scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://bad_hlod.gd" id="1"]\n'
            '[node name="BadHLOD" type="Node3D"]\nscript = ExtResource("1")\n',
            encoding="utf-8",
        )
        bad_hlod_output = root / "bad-hlod.json"
        run("res://bad_hlod.tscn", bad_hlod_output, warmup="2", expected=0)
        bad_hlod = json.loads(bad_hlod_output.read_text(encoding="utf-8"))
        bad_codes = {row["code"] for row in bad_hlod["capability_diagnostics"]}
        assert "hlod_cold_activation_gap" in bad_codes
        assert bad_hlod["categories"]["visibility_cold_gap_pairs"] == 1
        bad_profiles = {row["path"]: row for row in bad_hlod["visibility_profiles"]}
        assert bad_profiles["Habitat/Near"]["cold_end_activation"] == 29.0
        assert bad_profiles["Habitat/Far"]["cold_begin_activation"] == 35.0
        gap = next(row for row in bad_hlod["capability_diagnostics"]
                   if row["code"] == "hlod_cold_activation_gap")
        assert gap["count"] == 1
        assert abs(gap["pairs"][0]["gap_m"] - 6.0) < 1e-6
        print("PASS HLOD cold-start gap diagnosis", flush=True)

        # Corrected 42/30/5 ranges retain hysteresis while overlapping cold
        # activation thresholds (near <37 m, far >35 m).
        good_hlod_script = project / "good_hlod.gd"
        good_hlod_script.write_text(
            'extends Node3D\nfunc _ready():\n'
            ' var habitat=Node3D.new();habitat.name="Habitat";add_child(habitat)\n'
            ' var near=MeshInstance3D.new();near.name="Near";near.mesh=BoxMesh.new();'
            'near.visibility_range_end=42.0;near.visibility_range_end_margin=5.0;habitat.add_child(near)\n'
            ' var far=MeshInstance3D.new();far.name="Far";far.mesh=BoxMesh.new();'
            'far.visibility_range_begin=30.0;far.visibility_range_begin_margin=5.0;habitat.add_child(far)\n'
            ' var cam=Camera3D.new();cam.name="Camera";add_child(cam)\n'
            ' var occ=OccluderInstance3D.new();occ.name="Occluder";add_child(occ)\n'
            ' var env_node=WorldEnvironment.new();env_node.environment=Environment.new();add_child(env_node)\n',
            encoding="utf-8",
        )
        good_hlod_scene = project / "good_hlod.tscn"
        good_hlod_scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://good_hlod.gd" id="1"]\n'
            '[node name="GoodHLOD" type="Node3D"]\nscript = ExtResource("1")\n',
            encoding="utf-8",
        )
        good_hlod_output = root / "good-hlod.json"
        run("res://good_hlod.tscn", good_hlod_output, warmup="2", expected=0)
        good_hlod = json.loads(good_hlod_output.read_text(encoding="utf-8"))
        good_codes = {row["code"] for row in good_hlod["capability_diagnostics"]}
        assert "hlod_cold_activation_gap" not in good_codes
        assert good_hlod["categories"]["visibility_cold_gap_pairs"] == 0
        good_profiles = {row["path"]: row for row in good_hlod["visibility_profiles"]}
        assert good_profiles["Habitat/Near"]["cold_end_activation"] == 37.0
        assert good_profiles["Habitat/Far"]["cold_begin_activation"] == 35.0
        print("PASS HLOD cold-start overlap", flush=True)

        # Alpha/self fading can move otherwise opaque distance-LOD geometry into
        # a transparency-heavy path. This is not universally wrong, but should
        # be explicit evidence for volumetric/foliage-heavy scenes.
        alpha_hlod_script = project / "alpha_hlod.gd"
        alpha_hlod_script.write_text(
            'extends Node3D\nfunc _ready():\n'
            ' var reef=MeshInstance3D.new();reef.name="AlphaLOD";reef.mesh=BoxMesh.new();'
            'reef.visibility_range_end=120.0;reef.visibility_range_end_margin=20.0;'
            'reef.visibility_range_fade_mode=GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF;add_child(reef)\n'
            ' var cam=Camera3D.new();cam.name="Camera";add_child(cam)\n'
            ' var occ=OccluderInstance3D.new();occ.name="Occluder";add_child(occ)\n'
            ' var env_node=WorldEnvironment.new();env_node.environment=Environment.new();add_child(env_node)\n',
            encoding="utf-8",
        )
        alpha_hlod_scene = project / "alpha_hlod.tscn"
        alpha_hlod_scene.write_text(
            '[gd_scene load_steps=2 format=3]\n'
            '[ext_resource type="Script" path="res://alpha_hlod.gd" id="1"]\n'
            '[node name="AlphaHLOD" type="Node3D"]\nscript = ExtResource("1")\n',
            encoding="utf-8",
        )
        alpha_hlod_output = root / "alpha-hlod.json"
        run("res://alpha_hlod.tscn", alpha_hlod_output, warmup="2", expected=0)
        alpha_hlod = json.loads(alpha_hlod_output.read_text(encoding="utf-8"))
        alpha_codes = {row["code"] for row in alpha_hlod["capability_diagnostics"]}
        assert alpha_hlod["categories"]["visibility_range_alpha_fade"] == 1
        assert "hlod_alpha_fade_overdraw_risk" in alpha_codes
        alpha_diag = next(row for row in alpha_hlod["capability_diagnostics"]
                          if row["code"] == "hlod_alpha_fade_overdraw_risk")
        assert alpha_diag["severity"] == "info"
        assert alpha_diag["count"] == 1
        assert alpha_diag["ranged_geometry_total"] == 1
        print("PASS HLOD alpha-fade overdraw diagnosis", flush=True)

        print(json.dumps({
            "engine": report["engine"],
            "inspector_sha256": hashlib.sha256(inspector.read_bytes()).hexdigest(),
            "runtime_report_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        }, sort_keys=True))
    print("11/11 native runtime inspection cases passed", flush=True)


if __name__ == "__main__":
    main()
