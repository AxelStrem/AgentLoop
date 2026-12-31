extends "res://addons/agentloop_feedback/pictures.gd"

var given: Image


func capture(_feedback: Node) -> void:
	lines.clear()
	picture = given
