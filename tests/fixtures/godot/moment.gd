extends RefCounted
## The game's own state, as a project setting names it.


static func state_of(scene: Node, more: Dictionary = {}) -> Dictionary:
	return {"scene": scene.scene_file_path, "at": 0.1 + 0.2, "more": more, "paused": scene.get_tree().paused}


static func text_of(scene: Node) -> String:
	return "the state of %s" % scene.name


static func broken(scene: Node) -> Dictionary:
	var nothing: Node = null
	return {"name": nothing.name, "scene": scene.name}


static func half(scene: Node) -> Dictionary:
	return {"scene": str(scene.name), "rest": broken(scene)}


static func an_object(scene: Node) -> Node:
	return scene


static func for_a_number(number: int) -> int:
	return number


func not_static(_scene: Node) -> String:
	return "never"
