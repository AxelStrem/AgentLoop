extends "res://addons/agentloop_feedback/pictures.gd"

var given: Image


func capture(feedback: Node) -> void:
	_settings = feedback.get("settings")
	lines.clear()
	picture = given
