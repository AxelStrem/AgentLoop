@tool
extends EditorPlugin


func _enter_tree() -> void:
	_switch.call_deferred()


func _switch() -> void:
	for on: bool in [true, false]:
		EditorInterface.set_plugin_enabled("agentloop_feedback", on)
		print("RESULT ", JSON.stringify({
			"autoload": ProjectSettings.get_setting("autoload/AgentLoopFeedback", ""),
			"hotkey": ProjectSettings.get_setting("agentloop_feedback/hotkey", ""),
		}))
	get_tree().quit()
