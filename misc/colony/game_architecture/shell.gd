extends Node
## Persistent composition root. Only the world is replaced; HUD and session survive.
const EXPEDITION = preload("res://expedition.tscn")
const DEBRIEF = "res://debrief.tscn"
var current_world: Node
var transitioning: bool = false
var transitioning_failed: bool = false
var self_test: bool = false
var checks: Array[String] = []

func _ready() -> void:
	self_test = "--self-test" in OS.get_cmdline_user_args()
	Session.reset()
	Session.changed.connect(_update_hud)
	current_world = EXPEDITION.instantiate()
	$WorldSlot.add_child(current_world)
	current_world.exit_requested.connect(_on_exit)
	_update_hud()
	if self_test:
		call_deferred("_test")

func _update_hud() -> void:
	$HUD/Status.text = "Complete" if Session.completed else ("Reach extraction" if Session.collected else "Collect the beacon (W)")

func _on_exit() -> void:
	if transitioning or Session.completed:
		return
	transitioning = true
	# Area callbacks are dispatched while physics queries flush. Defer structural changes.
	call_deferred("_change_world")

func _change_world() -> void:
	if ResourceLoader.load_threaded_request(DEBRIEF, "PackedScene") != OK:
		transitioning_failed = true
		transitioning = false
		return
	var status = ResourceLoader.load_threaded_get_status(DEBRIEF)
	var deadline = Time.get_ticks_msec() + 10000
	while status == ResourceLoader.THREAD_LOAD_IN_PROGRESS and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
		status = ResourceLoader.load_threaded_get_status(DEBRIEF)
	if status != ResourceLoader.THREAD_LOAD_LOADED:
		transitioning_failed = true
		transitioning = false
		return
	var packed = ResourceLoader.load_threaded_get(DEBRIEF) as PackedScene
	if packed == null:
		transitioning_failed = true
		transitioning = false
		return
	var next = packed.instantiate()
	if next == null:
		transitioning_failed = true
		transitioning = false
		return
	if not Session.finish():
		next.free()
		transitioning_failed = true
		transitioning = false
		return
	$WorldSlot.remove_child(current_world)
	current_world.queue_free()
	current_world = next
	$WorldSlot.add_child(current_world)
	transitioning = false

func _record(condition: bool, name: String) -> bool:
	if not condition:
		printerr("FAIL ", name)
		Input.action_release("advance")
		get_tree().paused = false
		get_tree().quit(1)
		return false
	checks.append(name)
	print("PASS ", name)
	return true

func _test() -> void:
	await get_tree().physics_frame
	var player = current_world.player
	if not _record(not Session.finish() and not Session.completed, "objective gates completion"):
		return
	var original = player.position
	get_tree().paused = true
	Input.action_press("advance")
	for i in range(8):
		await get_tree().process_frame
	if not _record(player.position == original, "pause freezes gameplay"):
		return
	get_tree().paused = false
	for i in range(180):
		await get_tree().physics_frame
		if Session.collected:
			break
	if not _record(Session.collected and player.position.x > original.x, "input to physics movement to pickup"):
		return
	if not _record($HUD/Status.text == "Reach extraction", "domain event updates HUD"):
		return
	for i in range(240):
		await get_tree().physics_frame
		if Session.completed or transitioning_failed:
			break
	Input.action_release("advance")
	if not _record(Session.completed and current_world.name == "Debrief" and not transitioning_failed, "objective to threaded level transition"):
		return
	await get_tree().process_frame
	if not _record(not is_instance_valid(player) and $WorldSlot.get_child_count() == 1 and $HUD/Status.text == "Complete", "old world disposed; persistent UI retained"):
		return
	var path = "user://architecture_lab_" + str(Time.get_ticks_usec()) + ".json"
	var saved = Session.save_to(path)
	Session.reset()
	var restored = Session.load_from(path)
	var valid = restored and Session.completed and Session.collected and Session.world_id == "debrief"
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(path)
	if not _record(saved and valid, "versioned checkpoint round-trip"):
		return
	if not _record(not Session.restore({"version": 1, "collected": false, "completed": true, "world_id": "debrief"}) and Session.completed, "invalid checkpoint rejected without mutation"):
		return
	print(JSON.stringify({"schema": "colony.game-architecture-lab.v1", "passed": checks.size(), "checks": checks, "engine": Engine.get_version_info(), "scope": "headless single-player integration, not visual or multiplayer proof"}))
	get_tree().quit(0)
