@tool
extends EditorPlugin
## Puts the overlay into the game as an autoload, and its settings into the Project Settings.

const Settings = preload("settings.gd")
const AUTOLOAD: String = "AgentLoopFeedback"


func _enable_plugin() -> void:
	add_autoload_singleton(AUTOLOAD, (get_script() as Script).resource_path.get_base_dir() + "/feedback.gd")


func _disable_plugin() -> void:
	remove_autoload_singleton(AUTOLOAD)


func _enter_tree() -> void:
	Settings.declare()
