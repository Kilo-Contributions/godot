extends Node
## Persistent session authority. Presentation is a consumer, never an authority.
signal changed
var collected: bool = false
var completed: bool = false
var world_id: String = "expedition"

func reset() -> void:
	collected = false
	completed = false
	world_id = "expedition"
	changed.emit()

func collect() -> void:
	if not collected:
		collected = true
		changed.emit()

func finish() -> bool:
	if not collected or completed:
		return false
	completed = true
	world_id = "debrief"
	changed.emit()
	return true

func snapshot() -> Dictionary:
	return {"version": 1, "world_id": world_id, "collected": collected, "completed": completed}

func restore(data: Dictionary) -> bool:
	if data.get("version") != 1 or not data.get("collected") is bool or not data.get("completed") is bool:
		return false
	var c: bool = data["collected"]
	var done: bool = data["completed"]
	var w = data.get("world_id")
	if w != ("debrief" if done else "expedition") or (done and not c):
		return false
	collected = c
	completed = done
	world_id = w
	changed.emit()
	return true

func save_to(path: String) -> bool:
	var f = FileAccess.open(path, FileAccess.WRITE)
	if f == null:
		return false
	f.store_string(JSON.stringify(snapshot()))
	f.flush()
	var err = f.get_error()
	f.close()
	return err == OK

func load_from(path: String) -> bool:
	if not FileAccess.file_exists(path):
		return false
	var f = FileAccess.open(path, FileAccess.READ)
	if f == null:
		return false
	var data = JSON.parse_string(f.get_as_text())
	f.close()
	return data is Dictionary and restore(data)
