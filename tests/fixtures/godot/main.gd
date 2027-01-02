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


## As the system gives a key to the game, so that a dialog with the focus gets it.
func press(key: Key, ctrl: bool = false) -> void:
	for pressed: bool in [true, false]:
		var event: InputEventKey = InputEventKey.new()
		event.keycode = key
		event.unicode = key if key < 128 else 0
		event.pressed = pressed
		event.ctrl_pressed = ctrl
		Input.parse_input_event(event)
	Input.flush_buffered_events()
	await get_tree().process_frame


## Drags over the canvas, from and to fractions of the picture as it is shown. In two steps it is a click.
func drag(from: Vector2, to: Vector2, steps: int = 12) -> void:
	var canvas: Control = feedback.overlay.canvas
	var shown: Rect2 = canvas.shown()
	for step: int in steps:
		var at: Vector2 = canvas.get_global_transform() * (shown.position + shown.size * from.lerp(to, step / (steps - 1.0)))
		var event: InputEventMouse
		if step in [0, steps - 1]:
			event = InputEventMouseButton.new()
			event.button_index = MOUSE_BUTTON_LEFT
			event.pressed = step == 0
		else:
			event = InputEventMouseMotion.new()
		event.position = at
		event.global_position = at
		# In the root's own coordinates: a headless window is not of the project's size.
		var overlay: Window = feedback.overlay
		(get_tree().root if overlay.is_embedded() else overlay).push_input(event, true)
		await get_tree().process_frame


## Opens it over a picture of its own, as nothing is drawn under --headless.
func open() -> void:
	if DisplayServer.get_name() == "headless" and feedback.pictures.get("given") == null:
		feedback.pictures.set_script(load("res://given_picture.gd"))
		feedback.pictures.given = Image.create_empty(1280, 720, false, Image.FORMAT_RGB8)
		feedback.pictures.given.fill(Color("31506b"))
	await press(KEY_F9)
	for i: int in 3:
		await get_tree().process_frame


## Ticks the boxes under Attach, as all are off at first. Drawing ticks itself, and is off while nothing is drawn.
func tick_boxes() -> void:
	for box: CheckBox in feedback.overlay.boxes.values():
		if not box.disabled:
			box.button_pressed = true


func submitted() -> String:
	feedback.overlay.submit()
	return feedback.overlay.status.text if feedback.overlay != null else await settled()


## Waits until all is sent, or the queue has stopped: then why it did.
func settled() -> String:
	while feedback.outbox._running:
		await get_tree().process_frame
	return feedback.outbox.failure


func encoding() -> bool:
	return feedback.voice.recording != null and feedback.voice.recording.encoder != null


## Everything, over the overlay's own controls. The settings are asked for, as there are none yet.
func report(args: PackedStringArray) -> Dictionary:
	await open()
	tick_boxes()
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
	overlay.settings_box.server_field.text = args[0]
	overlay.settings_box.key_file_field.text = "osk_pasted_by_mistake"
	found["pasted"] = await submitted()
	overlay.settings_box.key_file_field.text = args[1]
	found["said"] = await submitted()
	found["open"] = feedback.overlay != null
	found["failed"] = feedback.failed_panel != null
	found["paused_after"] = get_tree().paused
	found["keys_seen"] = keys_seen
	return found


## Its first request goes to a proxy that swallows the answer to the append. The second try must not file twice.
func retry(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	await open()
	tick_boxes()
	feedback.overlay.words.text = "Once only"
	var first: String = await submitted()
	var panel: Window = feedback.failed_panel
	var found: Dictionary = {"first": first, "words": panel.words.text, "shown": panel.reason.text, "paused": get_tree().paused}
	panel.again_button.pressed.emit()
	found["second"] = await settled()
	found["open"] = feedback.failed_panel != null or get_tree().paused
	return found


## Writes, draws and speaks for so long, and presses Send while it still records. Returns what is so in the same frame.
func send_at_once(words: String, line_to: Vector2, spoken: float) -> Dictionary:
	await open()
	var overlay: Window = feedback.overlay
	var status: String = overlay.status.text
	overlay.words.text = words
	await drag(Vector2(0.2, 0.2), line_to)
	tick_boxes()
	feedback.voice.panel.recorder.source = tone()
	feedback.voice.panel.record_button.pressed.emit()
	await seconds(spoken)
	overlay.send_button.pressed.emit()
	return {"open": feedback.overlay != null, "paused": get_tree().paused, "waiting": feedback.outbox.reports.size(), "status": status}


## Three reports through a slow server that loses the answer to the first append: the second is sent while the first is
## on its way, and the third once that has failed and was left for later.
func queue(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	var arrived: Array = [0]
	feedback.sent.connect(func() -> void: arrived[0] += 1)
	var found: Dictionary = {"one": await send_at_once("One", Vector2(0.4, 0.5), 0.5)}
	found["two"] = await send_at_once("Two", Vector2(0.8, 0.3), 1.5)
	found["failure"] = await settled()
	var panel: Window = feedback.failed_panel
	found["heading"] = panel.heading.text
	found["held"] = [arrived[0], feedback.outbox.behind(), get_tree().paused]
	# The hotkey opens nothing over it, and the keys that the player presses for the game press no button.
	await press(KEY_F9)
	await press(KEY_SPACE)
	await press(KEY_ENTER)
	found["stays"] = feedback.failed_panel == panel and feedback.overlay == null and keys_seen == 0
	await press(KEY_ESCAPE)
	found["later"] = [feedback.failed_panel == null, get_tree().paused, feedback.outbox.reports.size()]
	found["three"] = await send_at_once("Three", Vector2(0.5, 0.9), 1.0)
	found["end"] = await settled()
	found["arrived"] = arrived[0]
	found["files"] = left_files()
	return found


## A report fails while the next is being written. Both then wait, and the first is thrown away.
func interrupted(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[2])
	await open()
	feedback.overlay.words.text = "Wrong"
	feedback.overlay.submit()
	await open()
	feedback.overlay.words.text = "Being written"
	await press(KEY_ESCAPE)
	var found: Dictionary = {"failure": await settled()}
	found["untouched"] = feedback.failed_panel == null and feedback.overlay.words.text == "Being written"
	found["status"] = feedback.overlay.status.text
	await press(KEY_ESCAPE)
	found["asked_anew"] = feedback.overlay != null
	await press(KEY_ESCAPE)
	found["shown_after"] = feedback.overlay == null and feedback.failed_panel != null and get_tree().paused
	feedback.failed_panel.later_button.pressed.emit()
	await open()
	found["told"] = feedback.overlay.status.text
	feedback.overlay.words.text = "Right"
	found["again"] = await submitted()
	feedback.settings.keep(args[0], args[1])
	feedback.failed_panel.throw_button.pressed.emit()
	found["asks"] = feedback.failed_panel != null
	feedback.failed_panel.throw_button.pressed.emit()
	found["end"] = await settled()
	found["closed"] = feedback.failed_panel == null and not get_tree().paused
	return found


## A key that is corrected where the failure is said.
func corrected(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[2])
	await open()
	feedback.overlay.words.text = "With the right key"
	var found: Dictionary = {"first": await submitted()}
	feedback.failed_panel.fields.key_file_field.text = "osk_pasted_by_mistake"
	feedback.failed_panel.again_button.pressed.emit()
	found["pasted"] = feedback.failed_panel.reason.text
	feedback.failed_panel.fields.key_file_field.text = args[1]
	feedback.failed_panel.again_button.pressed.emit()
	found["second"] = await settled()
	return found


## Parts of the game's own that refuse at once, fail late, and never answer.
func parts(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	feedback.outbox.patience_msec = 1000
	var part: RefCounted = load("res://late_part.gd").new()
	feedback.add_contributor(part)
	await open()
	tick_boxes()
	feedback.overlay.words.text = "Without the part"
	var found: Dictionary = {"refused": await submitted(), "open": feedback.overlay != null}
	part.refusal = ""
	found["late"] = await submitted()
	feedback.failed_panel.again_button.pressed.emit()
	found["late_again"] = await settled()
	part.silent = true
	await open()
	feedback.overlay.words.text = "Never whole"
	found["never"] = await submitted()
	feedback.failed_panel.again_button.pressed.emit()
	found["never_again"] = await settled()
	return found


## The game ends right after Send, while the recording is being made smaller.
func ended(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	await send_at_once("Gone", Vector2(0.4, 0.5), 1.0)
	await get_tree().process_frame
	return {"at_work": feedback.voice._handed_over.size()}


func kept_files() -> Array:
	var folder: String = "user://agentloop_feedback/outbox"
	return Array(DirAccess.get_files_at(folder)) if DirAccess.dir_exists_absolute(folder) else []


## Two reports, the first with a drawing and a recording, which are not sent when the game ends: it quits, or is killed
## as the editor's Stop does it. With `settle` it ends once the first has failed.
func unsent(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	await send_at_once("The first", Vector2(0.4, 0.5), 0.5)
	if args[2] != "settle":
		await open()
		feedback.overlay.words.text = "The second"
		feedback.overlay.submit()
	while not feedback.outbox.reports.all(func(report: RefCounted) -> bool: return report.whole):
		await get_tree().process_frame
	var found: Dictionary = {"failure": await settled() if args[2] == "settle" else "", "files": kept_files()}
	if args[2] == "kill":
		print("RESULT ", JSON.stringify(found))
		OS.kill(OS.get_process_id())
		await seconds(30)
	return found


## The game started again. It waits for what was kept, for so many seconds at most, and takes another game for stopped
## after as many as are given last.
func resumed(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	feedback.outbox.kept.look_msec = 200
	feedback.outbox.kept.stale = args[3].to_float()
	var arrived: Array = [0]
	feedback.sent.connect(func() -> void: arrived[0] += 1)
	var until: int = Time.get_ticks_msec() + int(args[2].to_float() * 1000)
	while Time.get_ticks_msec() < until and feedback.outbox.failure == "" \
			and (feedback.outbox.kept.others or not feedback.outbox.reports.is_empty()):
		await get_tree().process_frame
	return {"failure": feedback.outbox.failure, "arrived": arrived[0], "others": feedback.outbox.kept.others, "files": kept_files()}


## Another game took the report over while this one stood still. This one then leaves it alone.
func taken(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep("http://127.0.0.1:9", args[1])
	await open()
	feedback.overlay.words.text = "Theirs"
	var found: Dictionary = {"failed": await submitted() != ""}
	var folder: String = "user://agentloop_feedback/outbox/"
	for file: String in kept_files():
		if file.ends_with(".report"):
			DirAccess.rename_absolute(folder + file, folder + "1-1_" + file.get_slice("_", 1))
	feedback.settings.keep(args[0], args[1])
	feedback.failed_panel.again_button.pressed.emit()
	found["end"] = await settled()
	found["waiting"] = feedback.outbox.reports.size()
	found["files"] = kept_files()
	return found


## A part that failed is left out at Try again, and then the server does not answer.
func left_out(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep("http://127.0.0.1:9", args[1])
	var part: RefCounted = load("res://late_part.gd").new()
	part.refusal = ""
	feedback.add_contributor(part)
	await open()
	feedback.overlay.words.text = "Decided"
	var found: Dictionary = {"first": await submitted()}
	feedback.failed_panel.again_button.pressed.emit()
	found["second"] = await settled()
	return found


## An upload too big for the system to take in, to a server that reads nothing: the frames go on, and it gives up in time.
func stalled(args: PackedStringArray) -> Dictionary:
	var big: PackedByteArray = PackedByteArray()
	big.resize(60_000_000)
	var script: GDScript = load("res://addons/agentloop_feedback/request.gd")
	var start: int = Time.get_ticks_msec()
	var done: Array = []
	var ask: Callable = func() -> void:
		done.append(await feedback.Background.run(script.run.bind(args[0], "/", HTTPClient.METHOD_PUT, PackedStringArray(), big, 2.0)))
	ask.call()
	var last: int = start
	var longest: int = 0
	while done.is_empty():
		await get_tree().process_frame
		longest = maxi(longest, Time.get_ticks_msec() - last)
		last = Time.get_ticks_msec()
	return {"problem": done[0]["problem"], "took": last - start, "longest_frame": longest}


## A part of a report as the plugin's other parts will be.
func contributor(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	feedback.add_contributor(load("res://part.gd").new())
	await open()
	tick_boxes()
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
	while encoding():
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
	found["encoding"] = encoding()
	feedback.close()
	await seconds(0.5)
	found["left"] = feedback.voice.sound != null or encoding()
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
	# What a failure looks like, as nothing answers there.
	feedback.settings.server = "http://127.0.0.1:9"
	feedback.settings.key_file = ProjectSettings.globalize_path("res://look.key")
	FileAccess.open(feedback.settings.key_file, FileAccess.WRITE).store_string("not_a_key")
	feedback.overlay.submit()
	await settled()
	for i: int in 3:
		await RenderingServer.frame_post_draw
	var drawn: Window = feedback.failed_panel if not feedback.failed_panel.is_embedded() else get_tree().root
	drawn.get_texture().get_image().save_png(args[0].get_basename() + "-failed.png")
	feedback.close_failed()
	found["mouse_back"] = Input.mouse_mode == Input.MOUSE_MODE_HIDDEN
	return found


func block(called: String, size: Vector3, at: Vector3, script: Script = null) -> MeshInstance3D:
	var made: MeshInstance3D = MeshInstance3D.new()
	made.set_script(script)
	made.name = called
	made.mesh = BoxMesh.new()
	made.mesh.size = size
	made.position = at
	# Under --headless the engine knows no size of a mesh, and finds only what has a box given.
	if DisplayServer.get_name() == "headless":
		made.custom_aabb = made.mesh.get_aabb()
	return made


func rectangle(called: String, area: Rect2) -> ColorRect:
	var made: ColorRect = ColorRect.new()
	made.name = called
	made.position = area.position
	made.size = area.size
	made.color = Color.DARK_GREEN
	return made


## A crate in front of a wall, in a room that holds the camera, none of them with a collision shape; an interface that
## covers the screen with a bar in it; a sprite; and a second small view with a ball and a sign of its own.
func furnish() -> void:
	var camera: Camera3D = Camera3D.new()
	camera.name = "Eye"
	add_child(camera)
	add_child(block("Room", Vector3(60, 60, 60), Vector3.ZERO))
	add_child(block("Wall", Vector3(40, 40, 1), Vector3(0, 0, -12)))
	var crate: MeshInstance3D = block("Crate", Vector3(2, 2, 2), Vector3(0, 0, -6), load("res://crate.gd"))
	crate.friend = self
	crate.add_to_group("things")
	add_child(crate)
	var hidden: MeshInstance3D = block("Hidden", Vector3.ONE, Vector3(0, 0, -3))
	hidden.hide()
	add_child(hidden)

	var layer: CanvasLayer = CanvasLayer.new()
	layer.name = "Interface"
	add_child(layer)
	var whole: Control = Control.new()
	whole.name = "Whole"
	whole.size = Vector2(1280, 720)
	layer.add_child(whole)
	whole.add_child(rectangle("Bar", Rect2(600, 330, 200, 20)))
	var faded: ColorRect = rectangle("Faded", Rect2(0, 0, 1280, 720))
	faded.modulate.a = 0.0
	whole.add_child(faded)
	var narrow: Control = Control.new()
	narrow.name = "Narrow"
	narrow.size = Vector2(10, 10)
	narrow.clip_contents = true
	narrow.add_child(rectangle("Clipped", Rect2(0, 0, 1280, 720)))
	whole.add_child(narrow)

	var sprite: Sprite2D = Sprite2D.new()
	sprite.name = "Sprite"
	sprite.texture = ImageTexture.create_from_image(Image.create_empty(50, 50, false, Image.FORMAT_RGB8))
	sprite.position = Vector2(200, 200)
	sprite.rotation = PI / 4.0
	sprite.scale = Vector2(2, 2)
	add_child(sprite)

	var container: SubViewportContainer = SubViewportContainer.new()
	container.name = "Second"
	container.stretch = true
	container.stretch_shrink = 2
	container.position = Vector2(900, 400)
	container.size = Vector2(300, 200)
	var view: SubViewport = SubViewport.new()
	view.name = "View"
	view.own_world_3d = true
	container.add_child(view)
	view.add_child(Camera3D.new())
	view.add_child(block("Ball", Vector3.ONE, Vector3(0, 0, -4)))
	view.add_child(rectangle("Sign", Rect2(100, 0, 50, 20)))
	layer.add_child(container)

	var dialog: Window = Window.new()
	dialog.name = "Dialog"
	dialog.position = Vector2i(60, 500)
	dialog.size = Vector2i(200, 100)
	dialog.add_child(rectangle("Inside", Rect2(0, 0, 200, 50)))
	add_child(dialog)


## Clicks at a point of the game's own 1280 x 720. Returns what is listed there, by name.
func listed_at(at: Vector2) -> Array:
	await drag(at / Vector2(1280, 720), at / Vector2(1280, 720))
	return feedback.picks.panel.list.get_children().map(func(box: Button) -> String: return box.text.get_slice(" ", 0))


func tick(row: int) -> void:
	feedback.picks.panel.list.get_child(row).button_pressed = true


## Points at things, and makes the engine report errors, from a thread too.
func pick(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	furnish()
	for i: int in 3:
		push_error("The `lamp` is broken")
	push_warning("It gets dark")
	var thread: Thread = Thread.new()
	thread.start(func() -> void: push_error("From a thread"))
	thread.wait_to_finish()
	get_node("Crate").break_it()
	for i: int in 3:
		await get_tree().process_frame
	await open()
	tick_boxes()
	push_error("After it was opened")
	var overlay: Window = feedback.overlay
	overlay.tools["PICK"].button_pressed = true
	overlay.tools["PICK"].pressed.emit()
	await get_tree().process_frame
	var found: Dictionary = {"hint": feedback.picks.panel.hint.visible}
	# Something moves the camera though the game is paused: what counts is where it was in the picture.
	get_node("Eye").rotation.y = 1.0
	found["sprite"] = await listed_at(Vector2(200, 232))
	found["beside_sprite"] = await listed_at(Vector2(240, 240))
	found["view"] = await listed_at(Vector2(1050, 500))
	found["sign"] = await listed_at(Vector2(1150, 420))
	found["dialog"] = await listed_at(Vector2(100, 520))
	tick(0)
	found["crate"] = await listed_at(Vector2(640, 400))
	found["lines_drawn"] = feedback.pictures.lines.size()
	var rows: Array = feedback.picks.panel.list.get_children()
	rows[0].mouse_entered.emit()
	var around: Rect2 = Rect2(overlay.canvas.hovered[0], Vector2.ZERO)
	for point: Vector2 in overlay.canvas.hovered:
		around = around.expand(point)
	found["outline"] = [around.position.x, around.position.y, around.end.x, around.end.y]
	rows[0].mouse_exited.emit()
	found["left"] = overlay.canvas.hovered.is_empty()
	found["bar"] = await listed_at(Vector2(640, 340))
	tick(0)
	tick(1)
	await press(KEY_ESCAPE)
	found["asked"] = feedback.overlay != null
	# Taken back: the dialog's, which is still listed though the click was elsewhere.
	feedback.picks.panel.list.get_child(-1).button_pressed = false
	if args.size() > 2:
		feedback.picks.panel.list.get_child(1).mouse_entered.emit()
		overlay.words.text = "This crate should be bigger."
		for i: int in 3:
			await RenderingServer.frame_post_draw
		get_tree().root.get_texture().get_image().save_png(args[2])
	overlay.words.text = "These"
	found["said"] = await submitted()
	return found


## A fence of three posts, turned and tall, whose box together is before the camera though only the second post is.
## Its numbers are made here, as a MultiMesh keeps none under --headless; `drawn` asks a real one for them.
func instances(args: PackedStringArray) -> Dictionary:
	var finder: GDScript = feedback.picks.Finder
	var numbers: PackedFloat32Array = []
	var many: MultiMesh = MultiMesh.new()
	many.transform_format = MultiMesh.TRANSFORM_3D
	many.use_colors = true
	many.mesh = BoxMesh.new()
	many.instance_count = 3
	for i: int in 3:
		var post: Transform3D = Transform3D(Basis(Vector3.UP, 0.3).scaled(Vector3(1, 2, 1)), Vector3([-3, 3, 9][i], 0, -4))
		many.set_instance_transform(i, post)
		many.set_instance_color(i, Color.RED)
		for row: int in 3:
			numbers.append_array([post.basis.x[row], post.basis.y[row], post.basis.z[row], post.origin[row]])
		numbers.append_array([1.0, 0.0, 0.0, 1.0])
	if args.size() > 0 and args[0] == "drawn":
		numbers = finder._instances(many, [10] as Array[int])
	var at: Transform3D = Transform3D(Basis.IDENTITY, Vector3(0, 0, -1))
	var found: Dictionary = {}
	for each: Array in [["post", Vector3(3, 0.9, -5), 3], ["between", Vector3(0, 0, -5), 3], ["over", Vector3(3, 1.4, -5), 3],
			["not_shown", Vector3(3, 0, -5), 1]]:
		var hit: Dictionary = finder.nearest_instance(numbers, 3, each[2], many.mesh.get_aabb(), at, Vector3.ZERO, each[1].normalized())
		found[each[0]] = [hit["instance"], hit["place"].origin.x] if not hit.is_empty() else []
	return found


## One of the game's own dialogs, open and with the focus. Returns the window that has it.
func dialog_of(kind: String) -> Window:
	var made: Window
	match kind:
		"dialog":
			made = AcceptDialog.new()
			made.exclusive = false
		"exclusive":
			made = AcceptDialog.new()
		"popup":
			made = PopupPanel.new()
		"menu":
			made = PopupMenu.new()
			made.add_item("One")
		_:
			made = Window.new()
	made.hide()
	add_child(made)
	made.popup(Rect2i(50, 60, 300, 200))
	if kind == "field":
		var field: LineEdit = LineEdit.new()
		made.add_child(field)
		field.grab_focus()
	elif kind == "nested":
		# Its own dialog is drawn in it, and is exclusive.
		made.gui_embed_subwindows = true
		var inner: AcceptDialog = AcceptDialog.new()
		inner.hide()
		inner.position = Vector2i(5, 40)
		made.add_child(inner)
		inner.show()
		return inner
	return made


## Opens and closes the overlay over a dialog of each kind, with the hotkey that the project names.
func dialogs(_args: PackedStringArray) -> Dictionary:
	var hotkey: Key = OS.find_keycode_from_string(ProjectSettings.get_setting("agentloop_feedback/hotkey", "F9"))
	var found: Dictionary = {}
	for kind: String in ["window", "dialog", "exclusive", "popup", "menu", "field", "nested"]:
		var dialog: Window = dialog_of(kind)
		var exclusive: bool = dialog.exclusive
		await get_tree().process_frame
		var one: Dictionary = {"focused": dialog.has_focus()}
		await press(hotkey)
		one["opened"] = feedback.overlay != null
		found[kind] = one
		if feedback.overlay == null:
			return found
		one["stray"] = feedback.overlay.settings_box.server_field.text + feedback.overlay.words.text
		feedback.overlay.words.grab_focus()
		await press(KEY_X)
		one["typed"] = feedback.overlay.words.text
		feedback.overlay.words.text = ""
		await press(KEY_ESCAPE)
		one["closed"] = feedback.overlay == null
		one["back"] = dialog.visible and dialog.has_focus() and dialog.exclusive == exclusive
		if kind == "field":
			await press(KEY_Y)
			one["field"] = dialog.get_child(0).text
		await press(hotkey)
		one["again"] = feedback.overlay != null
		if feedback.overlay != null:
			feedback.close()
		(dialog.get_parent() if kind == "nested" else dialog).queue_free()
		await get_tree().process_frame
	# An exclusive dialog without the focus: the root's _input() gets nothing then.
	var left: Window = dialog_of("exclusive")
	var other: Window = dialog_of("window")
	other.hide()
	await press(hotkey)
	found["unfocused"] = {"focused": left.has_focus(), "opened": feedback.overlay != null}
	return found


## Takes the moment with nodes made by script, a cycle among them, and sends it. With a third argument, the current
## scene is one with a state() of its own.
func snapshot(args: PackedStringArray) -> Dictionary:
	feedback.settings.keep(args[0], args[1])
	furnish()
	get_node("Crate").friend.set_meta("crate", get_node("Crate"))
	var flat: Node3D = block("Flat", Vector3.ONE, Vector3(1, 2, 3))
	flat.scale = Vector3.ZERO
	get_node("Crate").add_child(flat)
	# The tree's root takes no child while the first scene is getting ready.
	await get_tree().process_frame
	if args.size() > 2:
		var scene: Node = Node.new()
		scene.name = "Stateful"
		scene.set_script(load("res://stateful.gd"))
		get_tree().root.add_child(scene)
		get_tree().current_scene = scene
	await get_tree().process_frame
	await open()
	tick_boxes()
	get_node("Crate").health = 1.0
	feedback.overlay.words.text = "As it is"
	return {"said": await submitted(), "open": feedback.overlay != null}


## Does to the overlay what the arguments say, in their order, and sends: `log=on` and `drawing=off` tick boxes; `dot`,
## `stroke` and `arrow` draw; `undo` takes back. Before them, `old` leaves a file as an earlier version kept it, and
## `blind` opens over no picture. Returns the boxes as the overlay opened, Drawing as [ticked, disabled] after each
## step, and the boxes of the report after it.
func attach(args: PackedStringArray) -> Dictionary:
	push_error("The lamp is broken")
	await get_tree().process_frame
	var steps: PackedStringArray = args.slice(2)
	if "old" in steps:
		var file: ConfigFile = ConfigFile.new()
		for key: String in ["screenshot", "drawing", "log", "tree", "state", "system"]:
			file.set_value("attach", key, true)
		# No version writes this one, and it is not to be read.
		file.set_value("ticked", "drawing", true)
		DirAccess.make_dir_recursive_absolute(feedback.settings.path().get_base_dir())
		file.save(feedback.settings.path())
		feedback.settings.read()
	if "blind" in steps:
		await press(KEY_F9)
	else:
		await open()
	var overlay: Window = feedback.overlay
	var found: Dictionary = {"boxes": ticked(), "drawing": []}
	for step: String in steps:
		match step:
			"old", "blind":
				continue
			"dot":
				await drag(Vector2(0.3, 0.3), Vector2(0.3, 0.3), 2)
			"stroke":
				await drag(Vector2(0.2, 0.2), Vector2(0.4, 0.5))
			"arrow":
				overlay.tools["ARROW"].pressed.emit()
				await drag(Vector2(0.5, 0.5), Vector2(0.7, 0.8))
				overlay.tools["PEN"].pressed.emit()
			"undo":
				overlay.canvas.undo()
			_:
				overlay.boxes[step.get_slice("=", 0)].button_pressed = step.get_slice("=", 1) == "on"
		if overlay.boxes.has("drawing"):
			found["drawing"].append([overlay.boxes["drawing"].button_pressed, overlay.boxes["drawing"].disabled])
	overlay.words.text = "Only this"
	overlay.settings_box.server_field.text = args[0]
	overlay.settings_box.key_file_field.text = args[1]
	found["said"] = await submitted()
	await open()
	found["next"] = ticked()
	found["next_disabled"] = feedback.overlay.boxes.has("drawing") and feedback.overlay.boxes["drawing"].disabled
	feedback.close()
	return found


func ticked() -> Dictionary:
	var all: Dictionary = {}
	for key: String in feedback.overlay.boxes:
		all[key] = feedback.overlay.boxes[key].button_pressed
	return all


## How the overlay is laid out: the lines that the Attach boxes take, and the sizes of the text.
func layout(_args: PackedStringArray) -> Dictionary:
	await open()
	var overlay: Window = feedback.overlay
	var boxes: Array = overlay.boxes.values()
	var lines: Dictionary = {}
	for box: CheckBox in boxes:
		lines[box.position.y] = true
	return {
		"boxes": boxes.size(), "lines": lines.size(),
		"told": boxes.all(func(box: CheckBox) -> bool: return box.tooltip_text != ""),
		"text": overlay.send_button.get_theme_font_size("font_size"),
		"box_text": boxes[0].get_theme_font_size("font_size"),
		# The game draws with the engine's theme too, which stays as it was.
		"engine": ThemeDB.get_default_theme().get_font_size("font_size", "Button"),
	}


## More nodes than the dump holds: how long it takes and what it keeps.
func crowd(_args: PackedStringArray) -> Dictionary:
	var branch: Node = Node.new()
	branch.name = "Branch"
	add_child(branch)
	await get_tree().process_frame
	for i: int in 20000:
		var each: Node = Node.new()
		each.name = "Long" + "g".repeat(200) + str(i)
		branch.add_child(each)
		if i == 0:
			each.add_child(Node.new())
	var last: Node = Node.new()
	last.name = "Last"
	get_tree().root.add_child(last)
	feedback.snapshot.capture(feedback)
	feedback.settings.attach("tree", true)
	var all: Dictionary = JSON.parse_string(feedback.snapshot.tree)
	return {
		# Without the plugin's own two, itself and its outbox.
		"all": get_tree().get_node_count() - 2, "written": all["nodes"].size(), "said": all["nodes_written"],
		"cut": all["nodes_cut"], "length": feedback.snapshot.tree.length(),
		"last": all["nodes"].any(func(node: Dictionary) -> bool: return node["path"] == "/root/Last"),
		"text": (await feedback.snapshot.collect())["text"],
	}
