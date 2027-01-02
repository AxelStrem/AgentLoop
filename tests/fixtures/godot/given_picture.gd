extends "res://addons/agentloop_feedback/pictures.gd"

var given: Image


func capture(feedback: Node) -> void:
	super(feedback)
	picture = given
