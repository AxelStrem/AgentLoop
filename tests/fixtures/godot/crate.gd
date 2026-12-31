extends MeshInstance3D
## A thing to point at, with variables of the kinds that are hard to write down.

@export var health: float = 3.5
var label: String = "a `crate`\n" + "x".repeat(1000)
var friend: Node
var rounds: Array = []
var many: Array = range(100)
var never: float = INF


func _init() -> void:
	rounds.append(rounds)


func break_it() -> void:
	friend = null
	print(friend.name)
