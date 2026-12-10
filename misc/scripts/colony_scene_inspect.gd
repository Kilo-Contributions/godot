extends SceneTree
## Colony-only saved SceneState inspection. Trusted projects only.
const MAX_NODES = 2000
const MAX_PROPS = 64
const MAX_GROUPS = 64
const MAX_CONNECTIONS = 2000
const MAX_DEPENDENCIES = 2000

func _initialize() -> void:
	call_deferred("_inspect")

func _inspect() -> void:
	var args = OS.get_cmdline_user_args()
	if args.size() != 2:
		printerr("Usage: -- res://scene.tscn /absolute/new-report.json")
		quit(2)
		return
	var path = args[0]
	var output = args[1]
	if not path.begins_with("res://") or path.contains("..") or not output.is_absolute_path() or FileAccess.file_exists(output):
		printerr("Expected a res:// scene and a new absolute output path")
		quit(2)
		return
	if not ResourceLoader.exists(path, "PackedScene"):
		printerr("Scene not found: ", path)
		quit(1)
		return
	var source_digest = FileAccess.get_sha256(path)
	if source_digest.length() != 64:
		printerr("Cannot fingerprint saved scene")
		quit(1)
		return
	var packed = ResourceLoader.load(path, "PackedScene", ResourceLoader.CACHE_MODE_IGNORE) as PackedScene
	if packed == null:
		printerr("Scene could not be loaded")
		quit(1)
		return
	var state = packed.get_state()
	var nodes: Array = []
	var types: Dictionary = {}
	var truncated = false
	var total = state.get_node_count()
	for i in range(total):
		var node_type = String(state.get_node_type(i))
		types[node_type] = types.get(node_type, 0) + 1
		if i >= MAX_NODES:
			truncated = true
			continue
		var properties: Array = []
		var script_path = ""
		var count = state.get_node_property_count(i)
		for j in range(count):
			var prop = String(state.get_node_property_name(i, j))
			if j < MAX_PROPS:
				properties.append(prop)
			if prop == "script":
				var script = state.get_node_property_value(i, j)
				if script is Resource:
					script_path = script.resource_path
		if count > MAX_PROPS:
			truncated = true
		var instance = state.get_node_instance(i)
		var placeholder = ""
		if state.is_node_instance_placeholder(i):
			placeholder = state.get_node_instance_placeholder(i)
		var groups = state.get_node_groups(i)
		if groups.size() > MAX_GROUPS:
			truncated = true
		nodes.append({
			"path": String(state.get_node_path(i)),
			"parent": String(state.get_node_path(i, true)),
			"type": node_type,
			"group_count": groups.size(),
			"groups": Array(groups.slice(0, MAX_GROUPS)),
			"script": script_path,
			"instance": instance.resource_path if instance != null else "",
			"placeholder": placeholder,
			"property_count": count,
			"property_names": properties,
		})
	var connections: Array = []
	var connection_count = state.get_connection_count()
	for i in range(mini(connection_count, MAX_CONNECTIONS)):
		connections.append({
			"source": String(state.get_connection_source(i)),
			"signal": String(state.get_connection_signal(i)),
			"target": String(state.get_connection_target(i)),
			"method": String(state.get_connection_method(i)),
		})
	var dependencies = ResourceLoader.get_dependencies(path)
	var dependency_count = dependencies.size()
	var base_state = state.get_base_scene_state()
	var source_unchanged = FileAccess.get_sha256(path) == source_digest
	var report = {
		"schema": "colony.godot.scene-inspection.v1",
		"scope": "saved_scene_state_only",
		"engine": Engine.get_version_info(),
		"scene": path,
		"scene_file_sha256": source_digest,
		"source_unchanged": source_unchanged,
		"base_scene": base_state.get_path() if base_state != null else "",
		"node_count": total,
		"node_types": types,
		"nodes": nodes,
		"connection_count": connection_count,
		"connections": connections,
		"dependency_count": dependency_count,
		"dependencies": Array(dependencies.slice(0, MAX_DEPENDENCIES)),
		"truncated": truncated or connection_count > MAX_CONNECTIONS or dependency_count > MAX_DEPENDENCIES,
		"runtime_proof": false,
	}
	var file = FileAccess.open(output, FileAccess.WRITE)
	if file == null:
		printerr("Cannot open report output")
		quit(2)
		return
	file.store_string(JSON.stringify(report) + "\n")
	file.flush()
	var write_error = file.get_error()
	file.close()
	quit(0 if write_error == OK and total > 0 and source_unchanged and not report["truncated"] else 1)
