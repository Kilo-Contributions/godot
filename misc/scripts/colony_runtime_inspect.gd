extends SceneTree
## Colony-only bounded live-scene inspection. Trusted isolated projects only.
## Boots one PackedScene, allows a bounded warmup, then emits structured runtime
## evidence without modifying project files.

const MAX_TRAVERSED_NODES := 50000
const MAX_SAMPLED_NODES := 2000
const MAX_WARMUP_FRAMES := 600

func _initialize() -> void:
	call_deferred("_inspect")

func _metric(id: int) -> float:
	var value := Performance.get_monitor(id)
	return float(value) if value != null else 0.0

func _inspect() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() < 2 or args.size() > 3:
		printerr("Usage: -- res://scene.tscn /absolute/new-report.json [warmup_frames]")
		quit(2)
		return
	var scene_path := String(args[0])
	var output := String(args[1])
	var warmup := 3
	if args.size() == 3:
		if not String(args[2]).is_valid_int():
			printerr("warmup_frames must be an integer")
			quit(2)
			return
		warmup = int(args[2])
	if warmup < 0 or warmup > MAX_WARMUP_FRAMES:
		printerr("warmup_frames outside bounded range")
		quit(2)
		return
	if not scene_path.begins_with("res://") or scene_path.contains("..") or not output.is_absolute_path() or FileAccess.file_exists(output):
		printerr("Expected a res:// scene and a new absolute output path")
		quit(2)
		return
	if not ResourceLoader.exists(scene_path, "PackedScene"):
		printerr("Scene not found: ", scene_path)
		quit(1)
		return

	var source_digest := FileAccess.get_sha256(scene_path)
	if source_digest.length() != 64:
		printerr("Cannot fingerprint runtime scene source")
		quit(1)
		return
	var packed := ResourceLoader.load(scene_path, "PackedScene") as PackedScene
	if packed == null:
		printerr("Scene could not be loaded")
		quit(1)
		return
	var instance := packed.instantiate()
	if instance == null:
		printerr("Scene could not be instantiated")
		quit(1)
		return
	root.add_child(instance)

	var start_process_frame := Engine.get_process_frames()
	var start_physics_frame := Engine.get_physics_frames()
	for _i in range(warmup):
		await process_frame

	if not is_instance_valid(instance):
		printerr("Scene instance disappeared during warmup")
		quit(1)
		return

	var queue: Array[Node] = [instance]
	var sampled: Array = []
	var type_counts: Dictionary = {}
	var script_counts: Dictionary = {}
	var groups_total := 0
	var traversed := 0
	var mesh_instances := 0
	var geometry_instances := 0
	var visibility_ranged_geometry := 0
	var visibility_range_begin_only := 0
	var visibility_range_end_only := 0
	var visibility_range_bounded := 0
	var visibility_profiles: Array = []
	var visibility_profiles_truncated := false
	var visibility_range_with_margin := 0
	var visibility_range_invalid := 0
	var visibility_range_alpha_fade := 0
	var visibility_cold_gap_pairs: Array = []
	var multimesh_nodes := 0
	var multimesh_capacity := 0
	var multimesh_visible := 0
	var multimesh_custom_aabb := 0
	var lights := 0
	var cameras := 0
	var gpu_particles := 0
	var cpu_particles := 0
	var physics_bodies := 0
	var physics_bodies_with_collision := 0
	var character_bodies := 0
	var rigid_bodies := 0
	var static_bodies := 0
	var collision_objects := 0
	var collision_shapes := 0
	var collision_polygons := 0
	var areas := 0
	var animation_players := 0
	var animation_trees := 0
	var skeletons := 0
	var navigation_regions := 0
	var navigation_links := 0
	var audio_players_3d := 0
	var world_environments := 0
	var camera_environments := 0
	var occluders_3d := 0
	var decals_3d := 0
	var reflection_probes := 0
	var fog_volumes := 0
	var lightmap_gi_nodes := 0
	var voxel_gi_nodes := 0
	var environment_features: Array = []
	var capture_environment := func(environment: Environment, path: String, source: String) -> void:
		if environment == null or environment_features.size() >= 32:
			return
		environment_features.append({
			"path": path,
			"source": source,
			"ssao": environment.ssao_enabled,
			"ssil": environment.ssil_enabled,
			"ssr": environment.ssr_enabled,
			"sdfgi": environment.sdfgi_enabled,
			"volumetric_fog": environment.volumetric_fog_enabled,
			"glow": environment.glow_enabled,
		})
	var traversal_truncated := false
	var sample_truncated := false

	while not queue.is_empty():
		if traversed >= MAX_TRAVERSED_NODES:
			traversal_truncated = true
			break
		var node: Node = queue.pop_back()
		traversed += 1
		var node_class: StringName = node.get_class()
		type_counts[node_class] = int(type_counts.get(node_class, 0)) + 1
		var script_path := ""
		var script: Variant = node.get_script()
		if script is Resource:
			script_path = script.resource_path
			if not script_path.is_empty():
				script_counts[script_path] = int(script_counts.get(script_path, 0)) + 1
		var node_groups: Array[StringName] = node.get_groups()
		groups_total += node_groups.size()
		if sampled.size() < MAX_SAMPLED_NODES:
			sampled.append({
				"path": String(instance.get_path_to(node)),
				"type": node_class,
				"script": script_path,
				"group_count": node_groups.size(),
			})
		elif sampled.size() == MAX_SAMPLED_NODES:
			sample_truncated = true

		if node is GeometryInstance3D:
			geometry_instances += 1
			var geometry := node as GeometryInstance3D
			var range_begin := geometry.visibility_range_begin
			var range_end := geometry.visibility_range_end
			if range_begin > 0.0 or range_end > 0.0:
				visibility_ranged_geometry += 1
				if geometry.visibility_range_begin_margin > 0.0 or geometry.visibility_range_end_margin > 0.0:
					visibility_range_with_margin += 1
				if geometry.visibility_range_fade_mode != GeometryInstance3D.VISIBILITY_RANGE_FADE_DISABLED:
					visibility_range_alpha_fade += 1
				if range_begin > 0.0 and range_end > 0.0 and range_begin >= range_end:
					visibility_range_invalid += 1
				if range_begin > 0.0 and range_end > 0.0:
					visibility_range_bounded += 1
				elif range_begin > 0.0:
					visibility_range_begin_only += 1
				else:
					visibility_range_end_only += 1
				if visibility_profiles.size() < 64:
					var begin_margin := geometry.visibility_range_begin_margin
					var end_margin := geometry.visibility_range_end_margin
					visibility_profiles.append({
						"path": String(instance.get_path_to(node)),
						"parent_path": String(instance.get_path_to(node.get_parent())) if node.get_parent() != null else "",
						"type": node.get_class(),
						"begin": range_begin,
						"end": range_end,
						"begin_margin": begin_margin,
						"end_margin": end_margin,
						"cold_begin_activation": range_begin + begin_margin if range_begin > 0.0 else 0.0,
						"cold_end_activation": maxf(0.0, range_end - end_margin) if range_end > 0.0 else 0.0,
						"fade_mode": geometry.visibility_range_fade_mode,
						"shadow_casting": geometry.cast_shadow,
					})
				else:
					visibility_profiles_truncated = true
		if node is MeshInstance3D:
			mesh_instances += 1
		if node is MultiMeshInstance3D:
			multimesh_nodes += 1
			var multi := (node as MultiMeshInstance3D).multimesh
			if multi != null:
				multimesh_capacity += multi.instance_count
				multimesh_visible += multi.instance_count if multi.visible_instance_count < 0 else mini(multi.visible_instance_count, multi.instance_count)
				if multi.custom_aabb.has_volume():
					multimesh_custom_aabb += 1
		if node is Light3D:
			lights += 1
		if node is Camera3D:
			cameras += 1
			var camera_environment := (node as Camera3D).environment
			if camera_environment != null:
				camera_environments += 1
				capture_environment.call(camera_environment, String(instance.get_path_to(node)), "Camera3D")
		if node is GPUParticles3D:
			gpu_particles += 1
		if node is CPUParticles3D:
			cpu_particles += 1
		if node is PhysicsBody3D:
			physics_bodies += 1
			var body_collision := false
			for owner_id in (node as PhysicsBody3D).get_shape_owners():
				if (node as PhysicsBody3D).shape_owner_get_shape_count(owner_id) > 0:
					body_collision = true
					break
			if body_collision:
				physics_bodies_with_collision += 1
		if node is CharacterBody3D:
			character_bodies += 1
		if node is RigidBody3D:
			rigid_bodies += 1
		if node is StaticBody3D:
			static_bodies += 1
		if node is CollisionObject3D:
			collision_objects += 1
		if node is CollisionShape3D:
			collision_shapes += 1
		if node is CollisionPolygon3D:
			collision_polygons += 1
		if node is Area3D:
			areas += 1
		if node is AnimationPlayer:
			animation_players += 1
		if node is AnimationTree:
			animation_trees += 1
		if node is Skeleton3D:
			skeletons += 1
		if node is NavigationRegion3D:
			navigation_regions += 1
		if node is NavigationLink3D:
			navigation_links += 1
		if node is AudioStreamPlayer3D:
			audio_players_3d += 1
		if node is OccluderInstance3D:
			occluders_3d += 1
		if node is Decal:
			decals_3d += 1
		if node is ReflectionProbe:
			reflection_probes += 1
		if node is FogVolume:
			fog_volumes += 1
		if node is LightmapGI:
			lightmap_gi_nodes += 1
		if node is VoxelGI:
			voxel_gi_nodes += 1
		if node is WorldEnvironment:
			world_environments += 1
			var world_environment := (node as WorldEnvironment).environment
			if world_environment != null:
				capture_environment.call(world_environment, String(instance.get_path_to(node)), "WorldEnvironment")

		var children: Array[Node] = node.get_children(true)
		for child in children:
			if child is Node:
				queue.append(child)

	# Best-effort sibling HLOD cold-start analysis. Godot's unset visibility
	# state activates begin-ranged geometry at begin+margin and end-ranged
	# geometry at end-margin. A sibling near/far pair with end activation below
	# begin activation has a first-sighting hole even when established-state
	# hysteresis overlaps.
	for near_row in visibility_profiles:
		if float(near_row.get("end", 0.0)) <= 0.0 or float(near_row.get("begin", 0.0)) > 0.0:
			continue
		for far_row in visibility_profiles:
			if far_row == near_row or String(far_row.get("parent_path", "")) != String(near_row.get("parent_path", "")):
				continue
			if float(far_row.get("begin", 0.0)) <= 0.0 or float(far_row.get("end", 0.0)) > 0.0:
				continue
			var near_activation := float(near_row.get("cold_end_activation", 0.0))
			var far_activation := float(far_row.get("cold_begin_activation", 0.0))
			if near_activation + 0.0001 < far_activation and visibility_cold_gap_pairs.size() < 32:
				visibility_cold_gap_pairs.append({
					"parent_path": near_row.get("parent_path", ""),
					"near_path": near_row.get("path", ""),
					"far_path": far_row.get("path", ""),
					"near_cold_end_activation": near_activation,
					"far_cold_begin_activation": far_activation,
					"gap_m": far_activation - near_activation,
				})

	var configured_occlusion := bool(ProjectSettings.get_setting_with_override("rendering/occlusion_culling/use_occlusion_culling"))
	var rendering_method := RenderingServer.get_current_rendering_method()
	var capability_diagnostics: Array = []
	if configured_occlusion and occluders_3d == 0:
		capability_diagnostics.append({
			"code": "occlusion_enabled_without_occluders",
			"severity": "warning",
			"message": "Project occlusion culling is enabled but this live scene contains no OccluderInstance3D nodes.",
		})
	elif not configured_occlusion and occluders_3d > 0:
		capability_diagnostics.append({
			"code": "occluders_present_but_occlusion_disabled",
			"severity": "warning",
			"message": "Live occluders exist but project occlusion culling is disabled.",
		})
	if visibility_range_invalid > 0:
		capability_diagnostics.append({
			"code": "invalid_visibility_ranges",
			"severity": "warning",
			"count": visibility_range_invalid,
			"message": "One or more bounded visibility ranges begin at or beyond their end distance.",
		})
	if not visibility_cold_gap_pairs.is_empty():
		capability_diagnostics.append({
			"code": "hlod_cold_activation_gap",
			"severity": "warning",
			"count": visibility_cold_gap_pairs.size(),
			"pairs": visibility_cold_gap_pairs,
			"message": "Sibling near/far visibility tiers leave a gap between unset-state cold activation thresholds; geometry can be invisible when first encountered inside that distance band.",
		})
	if visibility_ranged_geometry > 1 and visibility_range_with_margin == 0:
		capability_diagnostics.append({
			"code": "hlod_ranges_without_hysteresis_margin",
			"severity": "info",
			"count": visibility_ranged_geometry,
			"message": "Multiple visibility-ranged geometry instances have no begin/end margins; camera-boundary popping should be reviewed.",
		})
	if visibility_range_alpha_fade > 0:
		capability_diagnostics.append({
			"code": "hlod_alpha_fade_overdraw_risk",
			"severity": "info",
			"count": visibility_range_alpha_fade,
			"ranged_geometry_total": visibility_ranged_geometry,
			"message": "Visibility-ranged GeometryInstance3D nodes use alpha/self/dependency fading; review transparent overdraw and depth behavior in volumetrics, dense foliage and particle-heavy scenes.",
		})
	if multimesh_nodes > 0 and multimesh_custom_aabb == 0:
		capability_diagnostics.append({
			"code": "multimesh_without_custom_aabb",
			"severity": "info",
			"count": multimesh_nodes,
			"message": "MultiMesh instances exist without explicit custom AABBs; verify bounds remain conservative for procedural or animated instance placement.",
		})
	if visibility_profiles_truncated:
		capability_diagnostics.append({
			"code": "visibility_profile_sample_truncated",
			"severity": "info",
			"message": "Visibility-range census is complete but detailed profile samples exceeded the 64-row cap.",
		})
	if physics_bodies_with_collision < physics_bodies:
		capability_diagnostics.append({
			"code": "physics_bodies_without_collision_shapes",
			"severity": "warning",
			"count": physics_bodies - physics_bodies_with_collision,
			"physics_bodies_total": physics_bodies,
			"physics_bodies_with_collision": physics_bodies_with_collision,
			"message": "One or more PhysicsBody3D nodes have no registered collision shapes in their CollisionObject3D shape owners.",
		})
	if cameras == 0:
		capability_diagnostics.append({
			"code": "scene_without_camera",
			"severity": "info",
			"message": "No Camera3D exists in this live scene; acceptable for subsystem scenes, but not sufficient evidence for a playable presentation root.",
		})
	if world_environments == 0 and camera_environments == 0:
		capability_diagnostics.append({
			"code": "scene_without_environment_context",
			"severity": "info",
			"message": "No WorldEnvironment or Camera3D environment exists in this live scene; project defaults may be intentional, but scene-local environment context is absent.",
		})
	if skeletons > 0 and animation_players == 0 and animation_trees == 0:
		capability_diagnostics.append({
			"code": "skeletons_without_animation_runtime",
			"severity": "info",
			"count": skeletons,
			"message": "Skeleton3D nodes exist without AnimationPlayer or AnimationTree nodes in this live scene.",
		})
	if geometry_instances >= 256 and multimesh_nodes == 0:
		capability_diagnostics.append({
			"code": "dense_geometry_without_multimesh",
			"severity": "info",
			"count": geometry_instances,
			"message": "This scene contains at least 256 GeometryInstance3D nodes and no MultiMeshInstance3D batches; profile node/draw overhead before adding more density.",
		})
	if lights > 128:
		capability_diagnostics.append({
			"code": "high_light_count",
			"severity": "info",
			"count": lights,
			"message": "More than 128 Light3D nodes are live; verify clustered-light, shadow and fill-rate budgets on target hardware.",
		})
	if rendering_method != "forward_plus":
		for row in environment_features:
			var unsupported: Array[String] = []
			if bool(row.get("ssil", false)):
				unsupported.append("ssil")
			if bool(row.get("sdfgi", false)):
				unsupported.append("sdfgi")
			if bool(row.get("volumetric_fog", false)):
				unsupported.append("volumetric_fog")
			if not unsupported.is_empty():
				capability_diagnostics.append({
					"code": "forward_plus_environment_features_on_fallback_renderer",
					"severity": "warning",
					"path": row.get("path", ""),
					"features": unsupported,
					"rendering_method": rendering_method,
					"message": "Environment enables Forward+-class features while the active rendering method is a fallback renderer; verify the intended fallback appearance.",
				})

	var warning_count := 0
	var info_count := 0
	for diagnostic in capability_diagnostics:
		if String(diagnostic.get("severity", "")) == "warning":
			warning_count += 1
		elif String(diagnostic.get("severity", "")) == "info":
			info_count += 1
	var capability_summary := {
		"warnings": warning_count,
		"info": info_count,
		"attention_required": warning_count > 0,
		"promotion_authority": false,
		"scope": "bounded_structural_and_engine_capability_diagnostics_only",
	}

	var frames_drawn := Engine.get_frames_drawn()
	var report := {
		"schema": "colony.godot.runtime-inspection.v1",
		"scope": "instantiated_scene_after_bounded_warmup",
		"engine": Engine.get_version_info(),
		"scene": scene_path,
		"scene_file_sha256": source_digest,
		"source_unchanged": FileAccess.get_sha256(scene_path) == source_digest,
		"warmup_frames_requested": warmup,
		"process_frames_elapsed": Engine.get_process_frames() - start_process_frame,
		"physics_frames_elapsed": Engine.get_physics_frames() - start_physics_frame,
		"frames_drawn": frames_drawn,
		"display_server": DisplayServer.get_name(),
		"rendering_method": rendering_method,
		"rendering_driver": RenderingServer.get_current_rendering_driver_name(),
		"project_capabilities": {
			"occlusion_culling_enabled": configured_occlusion,
		},
		"capability_diagnostics": capability_diagnostics,
		"capability_summary": capability_summary,
		"scene_nodes_traversed": traversed,
		"node_types": type_counts,
		"script_instances": script_counts,
		"group_memberships": groups_total,
		"sample_nodes": sampled,
		"categories": {
			"mesh_instances": mesh_instances,
			"geometry_instances_3d": geometry_instances,
			"visibility_ranged_geometry_3d": visibility_ranged_geometry,
			"visibility_range_begin_only": visibility_range_begin_only,
			"visibility_range_end_only": visibility_range_end_only,
			"visibility_range_bounded": visibility_range_bounded,
			"visibility_range_with_margin": visibility_range_with_margin,
			"visibility_range_invalid": visibility_range_invalid,
			"visibility_range_alpha_fade": visibility_range_alpha_fade,
			"visibility_cold_gap_pairs": visibility_cold_gap_pairs.size(),
			"multimesh_nodes": multimesh_nodes,
			"multimesh_capacity": multimesh_capacity,
			"multimesh_visible": multimesh_visible,
			"multimesh_custom_aabb": multimesh_custom_aabb,
			"lights_3d": lights,
			"cameras_3d": cameras,
			"gpu_particles_3d": gpu_particles,
			"cpu_particles_3d": cpu_particles,
			"physics_bodies_3d": physics_bodies,
			"physics_bodies_with_collision_3d": physics_bodies_with_collision,
			"character_bodies_3d": character_bodies,
			"rigid_bodies_3d": rigid_bodies,
			"static_bodies_3d": static_bodies,
			"collision_objects_3d": collision_objects,
			"collision_shapes_3d": collision_shapes,
			"collision_polygons_3d": collision_polygons,
			"areas_3d": areas,
			"animation_players": animation_players,
			"animation_trees": animation_trees,
			"skeletons_3d": skeletons,
			"navigation_regions_3d": navigation_regions,
			"navigation_links_3d": navigation_links,
			"audio_stream_players_3d": audio_players_3d,
			"world_environments": world_environments,
			"camera_environments": camera_environments,
			"occluders_3d": occluders_3d,
			"decals_3d": decals_3d,
			"reflection_probes": reflection_probes,
			"fog_volumes": fog_volumes,
			"lightmap_gi_nodes": lightmap_gi_nodes,
			"voxel_gi_nodes": voxel_gi_nodes,
		},
		"visibility_profiles": visibility_profiles,
		"visibility_profiles_truncated": visibility_profiles_truncated,
		"environment_features": environment_features,
		"performance": {
			"fps": _metric(Performance.TIME_FPS),
			"process_seconds": _metric(Performance.TIME_PROCESS),
			"physics_process_seconds": _metric(Performance.TIME_PHYSICS_PROCESS),
			"global_node_count": _metric(Performance.OBJECT_NODE_COUNT),
			"render_objects_in_frame": _metric(Performance.RENDER_TOTAL_OBJECTS_IN_FRAME),
			"render_primitives_in_frame": _metric(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME),
			"render_draw_calls_in_frame": _metric(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
			"video_memory_bytes": _metric(Performance.RENDER_VIDEO_MEM_USED),
			"texture_memory_bytes": _metric(Performance.RENDER_TEXTURE_MEM_USED),
			"buffer_memory_bytes": _metric(Performance.RENDER_BUFFER_MEM_USED),
			"physics_3d_active_objects": _metric(Performance.PHYSICS_3D_ACTIVE_OBJECTS),
			"physics_3d_collision_pairs": _metric(Performance.PHYSICS_3D_COLLISION_PAIRS),
			"physics_3d_islands": _metric(Performance.PHYSICS_3D_ISLAND_COUNT),
			"render_metrics_meaningful": frames_drawn > 0,
		},
		"limits": {
			"max_traversed_nodes": MAX_TRAVERSED_NODES,
			"max_sampled_nodes": MAX_SAMPLED_NODES,
			"max_warmup_frames": MAX_WARMUP_FRAMES,
		},
		"sample_truncated": sample_truncated,
		"traversal_truncated": traversal_truncated,
		"truncated": traversal_truncated,
		"runtime_proof": true,
	}

	var file := FileAccess.open(output, FileAccess.WRITE)
	if file == null:
		printerr("Cannot open report output")
		instance.queue_free()
		quit(2)
		return
	file.store_string(JSON.stringify(report) + "\n")
	file.flush()
	var write_error := file.get_error()
	file.close()
	instance.queue_free()
	quit(0 if write_error == OK and traversed > 0 and report["source_unchanged"] and not traversal_truncated else 1)
