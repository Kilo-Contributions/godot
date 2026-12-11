extends Node3D
signal exit_requested
@onready var player: CharacterBody3D = $Player

func _ready() -> void:
	$Pickup.body_entered.connect(_on_pickup)
	$Exit.body_entered.connect(_on_exit)

func _on_pickup(body: Node3D) -> void:
	if body == player:
		Session.collect()
		$Pickup.set_deferred("monitoring", false)
		$Pickup.hide()

func _on_exit(body: Node3D) -> void:
	if body == player and Session.collected:
		exit_requested.emit()
