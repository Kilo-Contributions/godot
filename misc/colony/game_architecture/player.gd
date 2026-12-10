extends CharacterBody3D
## Same input action path for human and test bot.
@export var speed: float = 4.0
var ticks: int = 0

func _physics_process(_delta: float) -> void:
	ticks += 1
	velocity = Vector3(Input.get_action_strength("advance") * speed, 0.0, 0.0)
	move_and_slide()
