# Procedural world handoff lab

Use the paired Blender `world_handoff_fixture.py` output. Run the existing architecture project on an isolated trusted worker:

`godot --headless --audio-driver Dummy --fixed-fps 60 --path ABSOLUTE_PROJECT --script ABSOLUTE_WORLD_HANDOFF_SCRIPT -- ABSOLUTE_WORLD_GLB ABSOLUTE_NEW_REPORT`.

The GLTFDocument creates a scene, then the handoff makes the rendering/physics split explicit:
- exactly two semantic meshes, `WalkableFloor` and `TraversalBarrier`, create static trimesh collision;
- four `VisualPost_XX` nodes must share one imported Mesh resource;
- those four visual nodes are replaced by one `MultiMeshInstance3D` with four transforms;
- a direct ray must hit the imported barrier proxy;
- a ray through a visual-only post must remain collision-free;
- `NavigationRegion3D` bakes from static collider geometry only;
- NavigationServer must produce a real detour path, not merely a nonzero map iteration;
- a live `CharacterBody3D` + `NavigationAgent3D` must physically follow that detour with `move_and_slide`;
- the GLB SHA-256 must remain unchanged.

This proves that repeated decorative geometry can stay render-oriented while collision/navigation use deliberate proxy authority. It does not prove GPU draw-call performance, LOD/HLOD, streamed seam behavior, avoidance, multiplayer, visual quality or large-world memory. Production worlds should cell MultiMesh batches so their aggregate AABBs remain cullable, use authored collision/nav proxies, and qualify target-hardware budgets.

Source anchors remain the pinned Godot `NavigationRegion3D` bake, NavigationServer map/path contract, NavigationAgent update contract and MultiMesh runtime API. An exit 0 without the JSON receipt is not proof.
