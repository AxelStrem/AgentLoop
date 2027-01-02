extends "contributor.gd"
## What an agent needs to look at the same thing: the scene, the commit, the engine and the machine.

const Settings = preload("settings.gd")

var _scene: String = ""
var _window: String = ""
## The commit is read once, as the game starts: the checkout may move on while it runs.
var _commit: String = ""
var _git: Thread
var _settings: Settings


func _init() -> void:
	# A script that starts the game can say it in the environment: "<commit>", or "<commit> + local changes".
	_commit = OS.get_environment("GAME_REVISION").strip_edges()
	if _commit == "":
		_git = Thread.new()
		_git.start(_revision.bind(ProjectSettings.globalize_path("res://")))


## Before the game ends: a thread must be waited for.
func finish() -> void:
	if _git != null:
		_commit = _git.wait_to_finish()
		_git = null


func capture(feedback: Node) -> void:
	_settings = feedback.get("settings")
	var tree: SceneTree = feedback.get_tree()
	_scene = tree.current_scene.scene_file_path if tree.current_scene != null else ""
	_window = "%d x %d, %d frames a second" % [tree.root.size.x, tree.root.size.y, roundi(Engine.get_frames_per_second())]


func choices() -> Dictionary[String, String]:
	return {"system": "System"}


func choice_tooltips() -> Dictionary[String, String]:
	return {"system": "System information: the scene, the commit, the engine, the system, the graphics card and the window."}


func collect() -> Dictionary:
	if not _settings.attaches("system"):
		return {"text": "", "files": []}
	# The next report may be captured while this one waits for git.
	var scene: String = _scene
	var window: String = _window
	while _git != null and _git.is_alive():
		await (Engine.get_main_loop() as SceneTree).process_frame
	finish()
	var version: Dictionary = Engine.get_version_info()
	var facts: Array[String] = [
		"Sent from inside the game:", "",
		"- scene: " + ("`%s`" % scene if scene != "" else "none from a file"),
		"- commit: " + (_commit if _commit != "" else "unknown"),
		"- engine: Godot %s `%s`" % [version["string"], str(version["hash"]).left(9)],
		"- system: %s %s" % [OS.get_distribution_name(), OS.get_version()],
		"- graphics: %s, %s, %s" % [
			RenderingServer.get_video_adapter_name(), RenderingServer.get_current_rendering_driver_name(),
			RenderingServer.get_current_rendering_method()],
		"- window: " + window,
	]
	return {"text": "\n".join(facts), "files": []}


static func _revision(folder: String) -> String:
	var output: Array = []
	if OS.execute("git", ["-C", folder, "rev-parse", "HEAD"], output) != 0:
		return ""
	var commit: String = str(output[0]).strip_edges()
	output.clear()
	if OS.execute("git", ["-C", folder, "status", "--porcelain"], output) != 0:
		return commit + ", local changes unknown"
	return commit + (" + local changes" if str(output[0]).strip_edges() != "" else "")
