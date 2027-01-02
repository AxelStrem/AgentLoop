extends "contributor.gd"
## The moment itself, in two files: the whole scene tree as JSON, to read, and the game's own state as the game gives
## it, which a command of the game's may open again. Neither stops a report: what fails is said in its text.

const Settings = preload("settings.gd")
const Plain = preload("plain.gd")
const Picks = preload("picks.gd")
const Errors = preload("errors.gd")
const Background = preload("background.gd")
## Characters of JSON, some 250 a node. A file of a few megabytes still zips to some hundred kilobytes.
const LONGEST_TREE: int = 4_000_000
## Of one variable, and of a list in it: a table of hundreds of entries would take the place of many nodes, and its time.
const VALUES: int = 200
const ITEMS: int = 20
## Overseer takes no larger file.
const LARGEST_FILE: int = 8 * 1024 * 1024

## As JSON, or "" before the first report.
var tree: String = ""
## What the game gave, as it goes into its file, or "" if there is none.
var state: String = ""
## Why there is no state or what is wrong with it, or "".
var trouble: String = ""
## Nodes in `tree`, and those that were left out for its length.
var written: int = 0
var left_out: int = 0

var _errors: Errors
var _settings: Settings
## The engine's own value of each property, by class.
var _defaults: Dictionary[String, Dictionary] = {}


func _init(errors: Errors) -> void:
	_errors = errors


func capture(feedback: Node) -> void:
	_settings = feedback.get("settings")
	# The state first: reading the tree runs the getters of the game's variables, which may change something.
	_take_state(feedback.get_tree().current_scene)
	_take_tree(feedback)


func choices() -> Dictionary[String, String]:
	var all: Dictionary[String, String] = {"tree": "Tree"}
	# Most games give none, and a box for it would only puzzle.
	if state != "" or trouble != "":
		all["state"] = "State"
	return all


func choice_tooltips() -> Dictionary[String, String]:
	return {
		"tree": "Scene tree: every node and its variables, as they were at the hotkey.",
		"state": "Game state: what the game itself gives of that moment, to open it again.",
	}


func collect() -> Dictionary:
	var texts: Array[String] = []
	var files: Array[Dictionary] = []
	# All of this before the first await, as the next report may be captured after it.
	var with_state: bool = _settings.attaches("state")
	var with_tree: bool = _settings.attaches("tree") and tree != ""
	var given: String = state
	var wrong: String = trouble
	var dump: String = tree
	var nodes: int = written
	var cut: int = left_out
	if with_state and given != "":
		var zipped: PackedByteArray = await Background.run(_zipped.bind(given))
		if zipped.size() > LARGEST_FILE:
			texts.append("The game's own state is too large to send: %s zipped." % String.humanize_size(zipped.size()))
		else:
			files.append({"name": "state.json.gz", "data": zipped})
			texts.append("The game's own state at that moment: `tracker.py fetch {{state.json.gz}}`")
			var command: String = Settings.of_project(Settings.RESTORE)
			if command != "":
				texts.append("This opens it again, with the fetched file for the state:\n\n```\n%s\n```" % command)
	if with_state and wrong != "":
		texts.append(wrong)
	if with_tree:
		files.append({"name": "tree.json.gz", "data": await Background.run(_zipped.bind(dump))})
		texts.append("The scene tree at that moment, %d nodes with their variables, one a line%s: `tracker.py fetch {{tree.json.gz}}`" % [
			nodes, " (%d more were cut)" % cut if cut > 0 else ""])
	return {"text": "\n\n".join(texts), "files": files}


static func _zipped(text: String) -> PackedByteArray:
	return text.to_utf8_buffer().compress(FileAccess.COMPRESSION_GZIP)


func _take_state(scene: Node) -> void:
	state = ""
	trouble = ""
	var setting: String = Settings.of_project(Settings.STATE)
	var given: Callable
	if setting != "":
		var wrong: String = _wrong_with(setting)
		if wrong != "":
			trouble = "The game's own state is missing: %s." % wrong
			return
		var function: String = setting.get_slice(":", setting.get_slice_count(":") - 1)
		given = Callable(load(setting.trim_suffix(":" + function)) as Script, function).bind(scene)
	elif scene != null and scene.has_method("state") and scene.get_method_argument_count("state") == 0:
		given = Callable(scene, "state")
	else:
		return
	var before: int = _last_error()
	var value: Variant = _called(given)
	var error: String = _error_after(before)
	match typeof(value):
		TYPE_OBJECT, TYPE_CALLABLE, TYPE_SIGNAL, TYPE_RID:
			trouble = "The game's own state is missing: its function gave a %s, which is neither text nor plain data" % (
				value.get_class() if is_instance_valid(value) else type_string(typeof(value)))
		TYPE_STRING, TYPE_STRING_NAME:
			state = str(value)
		_:
			# A function that says what it returns gives an empty one of that after an error.
			if value:
				# With every digit, or what is opened from it would be a little off.
				state = JSON.stringify(value, "", false, true)
	if state == "" and trouble == "":
		trouble = "The game's own state is missing: its function gave nothing"
	if error != "":
		trouble = (trouble if trouble != "" else "The game's own state may be incomplete") + ". An error came while it was taken: " + error
	elif trouble != "":
		trouble += "."


## What keeps the project's setting from naming a function that can be called with a scene, or "".
static func _wrong_with(setting: String) -> String:
	var parts: int = setting.get_slice_count(":")
	var function: String = setting.get_slice(":", parts - 1)
	var path: String = setting.trim_suffix(":" + function)
	if parts < 3 or not path.begins_with("res://"):
		return "the setting %s is not `res://<script>.gd:<function>`" % Settings.STATE
	var script: Script = load(path) as Script if ResourceLoader.exists(path) else null
	if script == null:
		return "`%s` is no script that loads" % Errors.brief(path, 200)
	for method: Dictionary in script.get_script_method_list():
		if method["name"] != function or not method["flags"] & METHOD_FLAG_STATIC:
			continue
		var most: int = method["args"].size()
		if most >= 1 and most - method["default_args"].size() <= 1:
			return ""
	return "`%s` has no static function `%s` that takes the scene alone" % [Errors.brief(path, 200), Errors.brief(function, 100)]


## By itself, because an error in the call ends the function it is made from, which then gives null.
static func _called(function: Callable) -> Variant:
	return function.call()


func _last_error() -> int:
	var errors: Array = _errors.error_log.taken()["errors"] if _errors.error_log != null else []
	return errors[-1]["number"] if not errors.is_empty() else 0


## The first error since then, as the others may follow from it.
func _error_after(number: int) -> String:
	if _errors.error_log == null:
		return ""
	for each: Dictionary in _errors.error_log.taken()["errors"]:
		if each["number"] > number and each["kind"] != "WARNING":
			return "`%s`, `%s:%d` in `%s`" % [
				Errors.brief(each["message"], 300), Errors.brief(each["file"], 200), each["line"], Errors.brief(each["function"], 100)]
	return ""


## Level by level, so that what a long tree loses is its deepest nodes and not all that comes after its first branch.
func _take_tree(feedback: Node) -> void:
	var scene_tree: SceneTree = feedback.get_tree()
	var plain: Plain = Plain.new(VALUES, ITEMS)
	var lines: PackedStringArray = []
	var length: int = 0
	var level: Array[Node] = [scene_tree.root]
	left_out = 0
	while not level.is_empty():
		var next: Array[Node] = []
		for node: Node in level:
			if node == feedback:
				continue
			next.append_array(node.get_children())
			if length >= LONGEST_TREE:
				left_out += 1
				continue
			lines.append(JSON.stringify(_described(node, plain), "", false))
			length += lines[-1].length()
		level = next
	written = lines.size()
	var scene: Node = scene_tree.current_scene
	var head: Dictionary = {
		"current_scene": str(scene.get_path()) if scene != null else "", "paused": scene_tree.paused,
		"time_scale": Engine.time_scale, "seconds_since_start": Time.get_ticks_msec() / 1000.0,
		"nodes_written": written, "nodes_cut": left_out,
	}
	tree = JSON.stringify(head, "", false).trim_suffix("}") + ",\"nodes\":[\n" + ",\n".join(lines) + "\n]}\n"


## What is empty is left out, as most is for most nodes.
func _described(node: Node, plain: Plain) -> Dictionary:
	var script: Script = node.get_script()
	var made: Dictionary = {"path": str(node.get_path()), "class": node.get_class()}
	if node is CanvasItem or node is Node3D:
		made["visible"] = node.is_visible_in_tree()
	elif node is Window or node is CanvasLayer:
		made["visible"] = node.visible
	var more: Dictionary = {
		"scene_file": node.scene_file_path, "script": script.resource_path if script != null else "",
		"mesh": Picks.mesh_of(node), "groups": Picks.groups_of(node), "transform": Picks.transform_of(node),
		"variables": {}, "changed": {},
	}
	_read(node, plain, more["variables"], more["changed"])
	for key: String in more:
		if not more[key].is_empty():
			made[key] = more[key]
	return made


## The script's variables, and the engine's properties that are not as they are in a new node of the class.
func _read(node: Node, plain: Plain, variables: Dictionary, changed: Dictionary) -> void:
	var of_class: String = node.get_class()
	var defaults: Dictionary = _defaults.get_or_add(of_class, {})
	for property: Dictionary in node.get_property_list():
		var usage: int = property["usage"]
		var name: String = property["name"]
		if usage & PROPERTY_USAGE_SCRIPT_VARIABLE:
			plain.budget = VALUES
			variables[name] = plain.of(node.get(name))
			continue
		# The transform is written by itself, as it is in the world.
		if not usage & PROPERTY_USAGE_STORAGE or name == "script" or name == "transform":
			continue
		if not defaults.has(name):
			defaults[name] = ClassDB.class_get_property_default_value(of_class, name)
		var value: Variant = node.get(name)
		# Values of two types may not be compared at all.
		if typeof(value) != typeof(defaults[name]) or value != defaults[name]:
			plain.budget = VALUES
			changed[name] = plain.of(value)
