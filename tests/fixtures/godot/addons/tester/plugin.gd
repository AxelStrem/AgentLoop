@tool
extends EditorPlugin


func _enter_tree() -> void:
	_switch.call_deferred()


func _switch() -> void:
	for on: bool in [true, false]:
		EditorInterface.set_plugin_enabled("agentloop_feedback", on)
		var offer: Window = get_tree().root.find_child("AgentLoopVoiceOffer", true, false)
		var offered: bool = on and offer != null and offer.visible
		if offered:
			offer.get_ok_button().pressed.emit()
		print("RESULT ", JSON.stringify({
			"autoload": ProjectSettings.get_setting("autoload/AgentLoopFeedback", ""),
			"offered": offered,
			"microphone": ProjectSettings.get_setting_with_override("audio/driver/enable_input"),
			"hotkey": ProjectSettings.get_setting("agentloop_feedback/hotkey", ""),
		}))
	get_tree().quit()
