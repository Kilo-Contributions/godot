extends SceneTree
## Trusted generated GLB only. Native world handoff: render geometry -> collision -> nav -> movement.
var checks: Array[String] = []
var imported: Node3D
var actor: CharacterBody3D
var agent: NavigationAgent3D
var meshes: Array[MeshInstance3D] = []
var output_path: String
var source_path: String
var source_hash: String

func _initialize() -> void:
	call_deferred("_run")

func _check(ok: bool, label: String) -> bool:
	if not ok:
		printerr("FAIL ", label)
		quit(1)
		return false
	checks.append(label)
	print("PASS ", label)
	return true

func _collect(node: Node) -> void:
	if node is MeshInstance3D and node.mesh != null:
		meshes.append(node)
	for child in node.get_children():
		_collect(child)

func _run() -> void:
	var args = OS.get_cmdline_user_args()
	if args.size() != 2 or not args[0].is_absolute_path() or not args[1].is_absolute_path() or FileAccess.file_exists(args[1]):
		quit(2)
		return
	source_path = args[0]
	output_path = args[1]
	source_hash = FileAccess.get_sha256(source_path)
	if not _check(source_hash.length() == 64, "source fingerprint"):
		return
	var doc = GLTFDocument.new()
	var state = GLTFState.new()
	if not _check(doc.append_from_file(source_path, state) == OK, "glTF decoded"):
		return
	imported = doc.generate_scene(state) as Node3D
	if not _check(imported != null, "scene generated"):
		return
	var region = NavigationRegion3D.new()
	var nav = NavigationMesh.new()
	nav.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_STATIC_COLLIDERS
	nav.agent_radius = 0.5
	nav.agent_height = 1.5
	nav.agent_max_climb = 0.25
	region.navigation_mesh = nav
	root.add_child(region)
	region.add_child(imported)
	_collect(imported)
	if not _check(meshes.size() == 6, "two collision proxies plus four visual instances imported"):
		return
	var names: Array[String] = []
	var collision_meshes: Array[MeshInstance3D] = []
	var visual_meshes: Array[MeshInstance3D] = []
	for mesh in meshes:
		var mesh_name := String(mesh.name)
		names.append(mesh_name)
		if mesh_name == "WalkableFloor" or mesh_name == "TraversalBarrier":
			collision_meshes.append(mesh)
		elif mesh_name.begins_with("VisualPost_"):
			visual_meshes.append(mesh)
	if not _check(collision_meshes.size() == 2 and visual_meshes.size() == 4, "semantic collision and visual roles retained"):
		return
	var shared_visual_mesh := visual_meshes[0].mesh
	var shared_visual_source := true
	for mesh in visual_meshes:
		shared_visual_source = shared_visual_source and mesh.mesh == shared_visual_mesh
	if not _check(shared_visual_source, "visual instances share one imported mesh resource"):
		return
	var visual_probe_origin := visual_meshes[0].global_position
	var visual_batch := MultiMeshInstance3D.new()
	visual_batch.name = "VisualPostBatch"
	var visual_multimesh := MultiMesh.new()
	visual_multimesh.transform_format = MultiMesh.TRANSFORM_3D
	visual_multimesh.mesh = shared_visual_mesh
	visual_multimesh.instance_count = visual_meshes.size()
	var to_region := region.global_transform.affine_inverse()
	for i in visual_meshes.size():
		visual_multimesh.set_instance_transform(i, to_region * visual_meshes[i].global_transform)
	visual_batch.multimesh = visual_multimesh
	region.add_child(visual_batch)
	for mesh in visual_meshes:
		mesh.free()
	if not _check(visual_batch.multimesh.instance_count == 4, "visual instances collapsed into one MultiMesh batch"):
		return
	for mesh in collision_meshes:
		mesh.create_trimesh_collision()
	region.bake_navigation_mesh(false)
	if not _check(nav.get_polygon_count() > 0, "navigation bake produced polygons"):
		return
	var map = region.get_navigation_map()
	for i in range(300):
		await physics_frame
		if NavigationServer3D.map_get_iteration_id(map) > 0:
			break
	if not _check(NavigationServer3D.map_get_iteration_id(map) > 0, "navigation map synchronized"):
		return
	await physics_frame
	var space = region.get_world_3d().direct_space_state
	var ray = PhysicsRayQueryParameters3D.create(Vector3(-4, 0.75, 0), Vector3(4, 0.75, 0))
	var hit = space.intersect_ray(ray)
	if not _check(not hit.is_empty() and absf(hit["position"].x) < 0.6, "direct route blocked by imported collision proxy"):
		return
	var visual_ray := PhysicsRayQueryParameters3D.create(visual_probe_origin - Vector3.RIGHT * 0.3, visual_probe_origin + Vector3.RIGHT * 0.3)
	if not _check(space.intersect_ray(visual_ray).is_empty(), "visual-only instance contributes no physics collision"):
		return
	var start = Vector3(-4, 0.75, 0)
	var goal = Vector3(4, 0, 0)
	var path = PackedVector3Array()
	# The map can have an earlier iteration before the new region is committed.
	# Await actual route availability rather than a merely nonzero iteration ID.
	var nav_deadline = Time.get_ticks_msec() + 5000
	while Time.get_ticks_msec() < nav_deadline:
		path = NavigationServer3D.map_get_path(map, start, goal, true)
		if not path.is_empty():
			break
		await physics_frame
		await process_frame
	print("MAP_DIAGNOSTIC regions=", NavigationServer3D.map_get_regions(map).size(), " iteration=", NavigationServer3D.map_get_iteration_id(map), " start=", NavigationServer3D.map_get_closest_point(map, start), " goal=", NavigationServer3D.map_get_closest_point(map, goal))
	var detour = 0.0
	for point in path:
		detour = maxf(detour, absf(point.z))
	print("NAV_DIAGNOSTIC ", path, " detour=", detour, " polygons=", nav.get_polygon_count())
	if not _check(path.size() >= 3 and detour > 2.0 and path[path.size() - 1].distance_to(goal) < 0.6, "navmesh routes around barrier"):
		return
	actor = CharacterBody3D.new()
	actor.name = "NavigationActor"
	var collider = CollisionShape3D.new()
	var capsule = CapsuleShape3D.new()
	capsule.radius = 0.3
	capsule.height = 1.5
	collider.shape = capsule
	actor.add_child(collider)
	agent = NavigationAgent3D.new()
	agent.path_desired_distance = 0.3
	agent.target_desired_distance = 0.5
	actor.add_child(agent)
	root.add_child(actor)
	actor.global_position = start
	await physics_frame
	agent.target_position = goal
	var max_z = 0.0
	var frames = 0
	for i in range(600):
		await physics_frame
		frames += 1
		var next = agent.get_next_path_position()
		var delta = next - actor.global_position
		delta.y = 0
		actor.velocity = delta.normalized() * 3.0
		actor.move_and_slide()
		max_z = maxf(max_z, absf(actor.global_position.z))
		var remaining = Vector2(actor.global_position.x - goal.x, actor.global_position.z - goal.z).length()
		if remaining < 0.5:
			break
	var distance = Vector2(actor.global_position.x - goal.x, actor.global_position.z - goal.z).length()
	if not _check(distance < 0.5 and max_z > 2.0, "live actor traverses navigable detour"):
		return
	if not _check(FileAccess.get_sha256(source_path) == source_hash, "source GLB unchanged"):
		return
	var report = {"schema": "colony.world-handoff.godot.v2", "engine": Engine.get_version_info(),
		"glb_sha256": source_hash, "checks": checks, "mesh_names": names,
		"collision_proxy_names": ["WalkableFloor", "TraversalBarrier"],
		"visual_source_nodes": 4, "visual_multimesh_batches": 1,
		"visual_multimesh_instances": visual_multimesh.instance_count,
		"nav_polygons": nav.get_polygon_count(), "nav_path_points": path.size(),
		"path_detour_m": detour, "actor_detour_m": max_z, "actor_frames": frames,
		"goal_distance_m": distance, "render_proof": false,
		"proof_scope": "collision_nav_proxy_and_visual_batching_runtime_not_gpu_performance_or_art_quality"}
	var f = FileAccess.open(output_path, FileAccess.WRITE)
	if f == null:
		quit(2)
		return
	f.store_string(JSON.stringify(report) + "\n")
	f.flush()
	var err = f.get_error()
	f.close()
	quit(0 if err == OK else 2)
