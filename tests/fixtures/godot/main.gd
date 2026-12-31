extends Node2D
## Presses the plugin's own keys and buttons as a person would, one scenario a run (`-- <scenario>`), and prints what
## came of it as a line `RESULT {json}` for tests/test_godot_feedback.py.

## What reached the game's _input() while the overlay was open.
var keys_seen: int = 0
var feedback: Node


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	feedback = get_node("/root/AgentLoopFeedback")
	var args: PackedStringArray = OS.get_cmdline_user_args()
	var result: Dictionary = await call(args[0], args.slice(1))
	print("RESULT ", JSON.stringify(result))
	get_tree().quit()


func _draw() -> void:
	draw_rect(Rect2(0, 0, 1280, 720), Color("31506b"))
	draw_circle(Vector2(800, 300), 90, Color("e0b050"))


func _input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and feedback.overlay != null:
		keys_seen += 1


func press(key: Key, ctrl: bool = false) -> void:
	for pressed: bool in [true, false]:
		var event: InputEventKey = InputEventKey.new()
		event.keycode = key
		event.unicode = key if key < 128 else 0
		event.pressed = pressed
		event.ctrl_pressed = ctrl
		get_tree().root.push_input(event)
	await get_tree().process_frame


## Drags over the canvas, from and to fractions of the picture as it is shown.
func drag(from: Vector2, to: Vector2) -> void:
	var canvas: Control = feedback.overlay.canvas
	var shown: Rect2 = canvas.shown()
	for step: int in 12:
		var at: Vector2 = canvas.get_global_transform() * (shown.position + shown.size * from.lerp(to, step / 11.0))
		var event: InputEventMouse
		if step in [0, 11]:
			event = InputEventMouseButton.new()
			event.button_index = MOUSE_BUTTON_LEFT
			event.pressed = step == 0
		else:
			event = InputEventMouseMotion.new()
		event.position = at
		event.global_position = at
		# In the root's own coordinates: a headless window is not of the project's size.
		get_tree().root.push_input(event, true)
		await get_tree().process_frame


## Opens it over a picture of its own, as nothing is drawn under --headless.
func open() -> void:
	await press(KEY_F9)
	if feedback.pictures.picture == null and feedback.overlay != null:
		feedback.close()
		var picture: Image = Image.create_empty(1280, 720, false, Image.FORMAT_RGB8)
		picture.fill(Color("31506b"))
		feedback.pictures.set_script(load("res://given_picture.gd"))
		feedback.pictures.given = picture
		await press(KEY_F9)
	for i: int in 3:
		await get_tree().process_frame


func submitted() -> String:
	feedback.overlay.submit()
	while feedback.overlay != null and feedback.overlay._sending:
		await get_tree().process_frame
	return feedback.overlay.status.text if feedback.overlay != null else ""


## Everything, over the overlay's own controls. The settings are asked for, as there are none yet.
func report(args: PackedStringArray) -> Dictionary:
	await open()
	var overlay: Window = feedback.overlay
	var found: Dictionary = {"paused": get_tree().paused, "asked_settings": overlay.settings_box.visible}
	overlay.words.grab_focus()
	await press(KEY_X)
	found["typed"] = overlay.words.text
	overlay.words.text = "The sun is \"too big\".\nMake it smaller {{screenshot.webp}}"
	if args.size() > 2:
		for tool: String in ["PEN", "ARROW", "CIRCLE"]:
			overlay.tools[tool].button_pressed = true
			overlay.tools[tool].pressed.emit()
			await drag(Vector2(0.2, 0.2), Vector2(0.4, 0.5))
		found["lines"] = feedback.pictures.lines.size()
		overlay.canvas.undo()
		found["after_undo"] = feedback.pictures.lines.size()
	overlay.server_field.text = args[0]
	overlay.key_file_field.text = "osk_pasted_by_mistake"
	found["pasted"] = await submitted()
	overlay.key_file_field.text = args[1]
	found["said"] = await submitted()
	found["open"] = feedback.overlay != null
	found["paused_after"] = get_tree().paused
	found["keys_seen"] = keys_seen
	return found


## Its first request goes to a proxy that swallows the answer to the append. The second try must not file twice.
func retry(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	await open()
	feedback.overlay.words.text = "Once only"
	var first: String = await submitted()
	var words: String = feedback.overlay.words.text
	return {"first": first, "words": words, "second": await submitted(), "open": feedback.overlay != null}


## A part of a report as the plugin's other parts will be.
func contributor(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	feedback.add_contributor(load("res://part.gd").new())
	await open()
	return {"said": await submitted()}


## A sound for the overlay to record: three seconds of a tone in the left channel alone, over and over, at the rate
## and in the form that a sound file might have.
func tone() -> AudioStreamWAV:
	var made: AudioStreamWAV = AudioStreamWAV.new()
	made.format = AudioStreamWAV.FORMAT_16_BITS
	made.stereo = true
	made.mix_rate = 44100
	made.loop_mode = AudioStreamWAV.LOOP_FORWARD
	made.loop_end = 44100 * 3
	var data: PackedByteArray = PackedByteArray()
	data.resize(made.loop_end * 4)
	for i: int in made.loop_end:
		data.encode_s16(i * 4, roundi(sin(TAU * 500.0 * i / 44100.0) * 16000.0))
	made.data = data
	return made


func left_files() -> Array:
	var folder: String = "user://agentloop_feedback"
	return Array(DirAccess.get_files_at(folder)) if DirAccess.dir_exists_absolute(folder) else []


func seconds(count: float) -> void:
	await get_tree().create_timer(count).timeout


## Records, throws away, records again, listens and sends, all with the game paused.
func voice(args: PackedStringArray) -> Dictionary:
	var ffmpeg: String = args[2] if args.size() > 2 else ""
	var wrong: String = feedback.settings.keep(args[0], args[1], ffmpeg)
	var buses: int = AudioServer.bus_count
	await open()
	feedback.voice.panel.recorder.source = tone()
	var panel: Control = feedback.voice.panel
	panel.record_button.pressed.emit()
	await seconds(0.5)
	var found: Dictionary = {"wrong": wrong, "paused": get_tree().paused, "level": panel.meter.value,
		"muted": AudioServer.is_bus_mute(AudioServer.get_bus_index("AgentLoopFeedbackVoice"))}
	panel.record_button.pressed.emit()
	found["short"] = feedback.voice.sound.get_length()
	panel.discard_button.pressed.emit()
	found["discarded"] = feedback.voice.sound == null and not feedback.voice.has_words()
	panel.record_button.pressed.emit()
	await seconds(2.0)
	await press(KEY_ESCAPE)
	found["asked"] = feedback.overlay != null
	panel.record_button.pressed.emit()
	while feedback.voice._encoder != null:
		await get_tree().process_frame
	await get_tree().process_frame
	found["length"] = feedback.voice.sound.get_length()
	found["time"] = panel.time.text
	found["note"] = panel.message.text
	panel.listen_button.pressed.emit()
	await seconds(0.3)
	found["listening"] = panel._player.get_playback_position() > 0.0
	await seconds(0.2)
	found["buses_added"] = AudioServer.bus_count - buses
	found["said"] = await submitted()
	found["files"] = left_files()
	return found


## Sent while it still records, and closed while another is being made smaller.
func voice_at_once(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	await open()
	feedback.voice.panel.recorder.source = tone()
	feedback.voice.panel.record_button.pressed.emit()
	await seconds(1.0)
	var found: Dictionary = {"said": await submitted()}
	await open()
	feedback.voice.panel.recorder.source = tone()
	feedback.voice.panel.record_button.pressed.emit()
	await seconds(0.5)
	feedback.voice.panel.record_button.pressed.emit()
	await get_tree().process_frame
	found["encoding"] = feedback.voice._encoder != null
	feedback.close()
	await seconds(0.5)
	found["left"] = feedback.voice.sound != null or feedback.voice._encoder != null
	found["files"] = left_files()
	found["bus"] = AudioServer.get_bus_index("AgentLoopFeedbackVoice")
	return found


## With the real microphone's stream, of which a machine without sound has none.
func voice_silent(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	await open()
	var panel: Control = feedback.voice.panel
	var found: Dictionary = {"off": panel.record_button.disabled, "at_first": panel.message.text}
	if found["off"]:
		return found
	panel.record_button.pressed.emit()
	await seconds(2.5)
	found["while"] = panel.message.text
	found["said"] = await submitted()
	found["again"] = await submitted()
	return found


func cancel(_args: PackedStringArray) -> Dictionary:
	get_tree().paused = true
	await open()
	var opened: bool = feedback.overlay != null
	await press(KEY_ESCAPE)
	var found: Dictionary = {"opened": opened, "empty_closed": feedback.overlay == null, "still_paused": get_tree().paused}
	get_tree().paused = false
	await open()
	found["nothing_said"] = await submitted()
	feedback.overlay.words.text = "Something"
	await press(KEY_ESCAPE)
	found["asked"] = feedback.overlay != null
	await press(KEY_ESCAPE)
	found["closed"] = feedback.overlay == null
	found["paused"] = get_tree().paused
	return found


## For a look at it on a screen: saves the overlay as it is drawn. The mouse mode is checked here too, as there is
## none under --headless.
func look(args: PackedStringArray) -> Dictionary:
	Input.mouse_mode = Input.MOUSE_MODE_HIDDEN
	for i: int in 5:
		await get_tree().process_frame
	await open()
	feedback.overlay.words.text = "The sun is too big. Make it smaller."
	if args.size() > 1:
		feedback.voice.panel.recorder.source = tone()
		feedback.voice.panel.record_button.pressed.emit()
		await seconds(1.5)
		if args[1] == "recorded":
			feedback.voice.panel.record_button.pressed.emit()
			await seconds(1.5)
	feedback.overlay.settings_box.hide()
	feedback.overlay.tools["CIRCLE"].button_pressed = true
	feedback.overlay.tools["CIRCLE"].pressed.emit()
	await drag(Vector2(0.52, 0.25), Vector2(0.73, 0.6))
	feedback.overlay.tools["ARROW"].button_pressed = true
	feedback.overlay.tools["ARROW"].pressed.emit()
	await drag(Vector2(0.3, 0.8), Vector2(0.5, 0.55))
	for i: int in 3:
		await RenderingServer.frame_post_draw
	get_tree().root.get_texture().get_image().save_png(args[0])
	var marked: Image = feedback.pictures.picture.duplicate()
	feedback.pictures.mark(marked, feedback.pictures.lines, feedback.pictures.line_width())
	marked.save_png(args[0].get_basename() + "-marked.png")
	var found: Dictionary = {
		"embedded": feedback.overlay.is_embedded(), "size": str(feedback.overlay.size),
		"mouse_shown": Input.mouse_mode == Input.MOUSE_MODE_VISIBLE,
	}
	if not feedback.overlay.is_embedded():
		feedback.overlay.get_texture().get_image().save_png(args[0])
	feedback.close()
	found["mouse_back"] = Input.mouse_mode == Input.MOUSE_MODE_HIDDEN
	return found
