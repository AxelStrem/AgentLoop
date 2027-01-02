extends "res://addons/agentloop_feedback/contributor.gd"

signal never

var refusal: String = "Not like this."
var silent: bool = false


func problem() -> String:
	return refusal


func collect() -> Dictionary:
	if silent:
		await never
	await (Engine.get_main_loop() as SceneTree).process_frame
	return {"error": "The part broke."}
