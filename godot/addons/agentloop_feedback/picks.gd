extends "contributor.gd"
## The nodes that the person pointed at in the picture: what each is and where it comes from in the text, and all its
## script's variables in a file.

const Finder = preload("finder.gd")
const Plain = preload("plain.gd")
const Errors = preload("errors.gd")
const PickPanel = preload("pick_panel.gd")
## Variables of each node in the text, the rest being in the file.
const SHOWN: int = 6

var finder: Finder = Finder.new()
## By the node's id, in the order they were chosen: {"found", "facts"}. The facts are taken as it is chosen.
var chosen: Dictionary[int, Dictionary] = {}
## Null while the overlay is closed.
var panel: PickPanel


func capture(feedback: Node) -> void:
	chosen.clear()
	finder.capture(feedback)


func controls(overlay: Window) -> Control:
	panel = PickPanel.new()
	panel.setup(self, overlay)
	return panel


func has_work() -> bool:
	return not chosen.is_empty()


func choose(found: Finder.Found, on: bool) -> void:
	if not on:
		chosen.erase(found.id)
	elif is_instance_valid(found.node):
		chosen[found.id] = {"found": found, "facts": facts_of(found)}


func collect() -> Dictionary:
	if chosen.is_empty():
		return {"text": "", "files": []}
	var all: Array = chosen.values().map(func(each: Dictionary) -> Dictionary: return each["facts"])
	var text: String = "What I pointed at in the picture:\n"
	for facts: Dictionary in all:
		text += "\n" + _line(facts)
	text += "\n\nWith all their variables: `tracker.py fetch {{picked.json.gz}}`"
	var file: PackedByteArray = JSON.stringify(all, "  ", false).to_utf8_buffer().compress(FileAccess.COMPRESSION_GZIP)
	return {"text": text, "files": [{"name": "picked.json.gz", "data": file}]}


static func _line(facts: Dictionary) -> String:
	var line: String = "- `%s` (%s)" % [Errors.brief(facts["path"], 300), facts["class"]]
	if facts["scene_file"] != "":
		line += ", from `%s`" % facts["scene_file"]
	if facts["script"] != "":
		line += ", script `%s`" % facts["script"]
	if facts["mesh"] != "":
		line += ", mesh `%s`" % Errors.brief(facts["mesh"], 200)
	if facts["instance"] >= 0:
		line += ", its instance %d at %s" % [facts["instance"], facts["instance_at"]]
	if not facts["groups"].is_empty():
		line += ", in the groups `%s`" % Errors.brief(", ".join(facts["groups"]), 200)
	var place: Array[String] = []
	for key: String in facts["transform"]:
		place.append("%s %s" % [key.replace("_", " "), facts["transform"][key]])
	line += ". In the world: " + ", ".join(place)
	var values: Array[String] = []
	for key: String in facts["variables"]:
		if values.size() == SHOWN:
			values.append("...")
			break
		values.append("`%s = %s`" % [key, Errors.brief(JSON.stringify(facts["variables"][key]), 60)])
	if not values.is_empty():
		line += "\n  - " + ", ".join(values)
	return line


static func facts_of(found: Finder.Found) -> Dictionary:
	var node: Node = found.node
	var script: Script = node.get_script()
	var from: Node = node
	while from != null and from.scene_file_path == "":
		from = from.get_parent()
	var around: Rect2 = Rect2()
	if not found.lines.is_empty():
		around = Rect2(found.lines[0], Vector2.ZERO)
		for point: Vector2 in found.lines:
			around = around.expand(point)
	return {
		"path": str(node.get_path()),
		"class": node.get_class(),
		"scene_file": from.scene_file_path if from != null else "",
		"script": script.resource_path if script != null else "",
		"mesh": mesh_of(node),
		"instance": found.instance,
		"instance_at": str(found.instance_at) if found.instance >= 0 else "",
		"groups": groups_of(node),
		"transform": transform_of(node),
		"in_picture": {"from": str(around.position.round()), "to": str(around.end.round())},
		"variables": Plain.new().variables(node),
	}


static func groups_of(node: Node) -> Array:
	# The engine's own groups begin with an underscore.
	return node.get_groups().map(func(each: StringName) -> String: return str(each)) \
			.filter(func(each: String) -> bool: return not each.begins_with("_"))


## The file or the name of what it draws, which says more than its path where a script made it.
static func mesh_of(node: Node) -> String:
	var mesh: Mesh = null
	if node is MeshInstance3D or node is MeshInstance2D:
		mesh = node.mesh
	elif node is MultiMeshInstance3D and node.multimesh != null:
		mesh = node.multimesh.mesh
	if mesh == null:
		return ""
	return mesh.resource_path if mesh.resource_path != "" else mesh.resource_name


static func transform_of(node: Node) -> Dictionary:
	if node is Node3D:
		return {
			"position": str(node.global_position), "rotation_degrees": str(node.global_rotation_degrees),
			"scale": str(node.global_basis.get_scale()),
		}
	if node is Control:
		return {"position": str(node.global_position), "size": str(node.size)}
	if node is Node2D:
		return {
			"position": str(node.global_position), "rotation_degrees": str(node.global_rotation_degrees),
			"scale": str(node.global_scale),
		}
	return {}
