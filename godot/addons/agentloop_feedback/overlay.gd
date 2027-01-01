extends Window
## What the hotkey opens. It is a window and not a layer of the game's own interface, because a window takes the
## keyboard for itself: typing here does not reach the game's _input().

const Feedback = preload("feedback.gd")
const Settings = preload("settings.gd")
const Contributor = preload("contributor.gd")
const Canvas = preload("canvas.gd")

var words: TextEdit = TextEdit.new()
var canvas: Canvas = Canvas.new()
var send_button: Button = Button.new()
var cancel_button: Button = Button.new()
var status: Label = Label.new()
var server_field: LineEdit = LineEdit.new()
var key_file_field: LineEdit = LineEdit.new()
var ffmpeg_field: LineEdit = LineEdit.new()
var settings_box: VBoxContainer = VBoxContainer.new()
var tools: Dictionary[String, Button] = {}
## What the report attaches, by contributor.gd's keys.
var boxes: Dictionary[String, CheckBox] = {}

var _feedback: Node
var _sending: bool = false
## Escape was pressed once with something to lose.
var _asked: bool = false


func setup(feedback: Node) -> void:
	_feedback = feedback
	title = "Feedback"
	# The engine's own look, whatever theme the game sets.
	theme = ThemeDB.get_default_theme()
	process_mode = Node.PROCESS_MODE_ALWAYS
	# Until _ready(): what kind of window it is can be set only while it is hidden.
	hide()
	var root: Window = feedback.get_tree().root
	# A game drawn at a low resolution and scaled up has too few pixels for text.
	if root.content_scale_mode == Window.CONTENT_SCALE_MODE_VIEWPORT and "force_native" in self \
			and DisplayServer.has_feature(DisplayServer.FEATURE_SUBWINDOWS):
		set("force_native", true)
	_build()


func _ready() -> void:
	close_requested.connect(cancel)
	window_input.connect(_on_input)
	show()
	if is_embedded():
		borderless = true
		_cover()
		get_tree().root.size_changed.connect(_cover)
	else:
		size = Vector2i(DisplayServer.screen_get_usable_rect(DisplayServer.window_get_current_screen()).size * 0.8)
		move_to_center()
	grab_focus()
	if _feedback.settings.complete():
		words.grab_focus()
	else:
		settings_box.show()
		server_field.grab_focus()


func _cover() -> void:
	position = Vector2i.ZERO
	size = Vector2i(get_tree().root.get_visible_rect().size)


func _on_input(event: InputEvent) -> void:
	var key: InputEventKey = event as InputEventKey
	if key == null or not key.pressed or key.echo:
		return
	if key.keycode == KEY_ESCAPE:
		set_input_as_handled()
		cancel()
	elif key.keycode in [KEY_ENTER, KEY_KP_ENTER] and key.is_command_or_control_pressed():
		set_input_as_handled()
		submit()


## Closes, asking for a second press when that would throw something away.
func cancel() -> void:
	if _sending:
		return
	if not _asked and (words.text.strip_edges() != "" or _has_work()):
		_asked = true
		say("Press Cancel or Escape again to throw this report away.")
		return
	_feedback.close()


func submit() -> void:
	if _sending:
		return
	_asked = false
	if words.text.strip_edges() == "" and not _said():
		say("Say what it is about first.")
		words.grab_focus()
		return
	if settings_box.visible or not _feedback.settings.complete():
		settings_box.show()
		if not _keep_settings():
			return
	_set_sending(true)
	say("Sending...", false)
	var error: String = await _feedback.send(words.text)
	_set_sending(false)
	if error != "":
		say(error + " Nothing is lost: you can send it again.")
		return
	_feedback.close()


func say(message: String, wrong: bool = true) -> void:
	status.text = message
	status.modulate = Color("ffb86b") if wrong else Color.WHITE


## The report is not what it was when Escape asked: it asks anew.
func changed() -> void:
	_asked = false


func is_sending() -> bool:
	return _sending


func _said() -> bool:
	return _feedback.contributors.any(func(each: Contributor) -> bool: return each.has_words())


func _has_work() -> bool:
	return _feedback.contributors.any(func(each: Contributor) -> bool: return each.has_work())


func _keep_settings() -> bool:
	var error: String = _feedback.settings.keep(server_field.text, key_file_field.text, ffmpeg_field.text)
	if error != "":
		say(error)
		return false
	settings_box.hide()
	return true


func _set_sending(on: bool) -> void:
	_sending = on
	send_button.disabled = on
	cancel_button.disabled = on
	words.editable = not on
	canvas.enabled = not on
	for key: String in boxes:
		boxes[key].disabled = on


func _build() -> void:
	var back: Panel = Panel.new()
	var flat: StyleBoxFlat = StyleBoxFlat.new()
	flat.bg_color = Color("343a46")
	back.add_theme_stylebox_override("panel", flat)
	back.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(back)
	var margin: MarginContainer = MarginContainer.new()
	margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	for side: String in ["left", "top", "right", "bottom"]:
		margin.add_theme_constant_override("margin_" + side, 12)
	back.add_child(margin)
	var row: HBoxContainer = HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	margin.add_child(row)

	var left: VBoxContainer = VBoxContainer.new()
	left.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(left)
	if _feedback.pictures.picture != null:
		left.add_child(_toolbar())
	canvas.setup(_feedback.pictures)
	canvas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	canvas.clip_contents = true
	left.add_child(canvas)

	# Scrolls when the parts need more room than a small window has. Send and Cancel stay in sight below.
	var side_column: VBoxContainer = VBoxContainer.new()
	side_column.custom_minimum_size.x = 340
	row.add_child(side_column)
	var scroll: ScrollContainer = ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	side_column.add_child(scroll)
	var parts: VBoxContainer = VBoxContainer.new()
	parts.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parts.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.add_child(parts)

	words.placeholder_text = "What is happening, and what should happen?"
	words.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	words.custom_minimum_size.y = 140
	words.size_flags_vertical = Control.SIZE_EXPAND_FILL
	words.text_changed.connect(changed)
	parts.add_child(words)
	for contributor: Contributor in _feedback.contributors:
		var control: Control = contributor.controls(self)
		if control != null:
			parts.add_child(control)
	_build_settings()
	parts.add_child(settings_box)

	side_column.add_child(_attached())
	status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	side_column.add_child(status)
	var buttons: HBoxContainer = HBoxContainer.new()
	side_column.add_child(buttons)
	var gear: Button = Button.new()
	gear.text = "Settings"
	gear.pressed.connect(func() -> void: settings_box.visible = not settings_box.visible)
	buttons.add_child(gear)
	buttons.add_spacer(false)
	cancel_button.text = "Cancel"
	cancel_button.pressed.connect(cancel)
	buttons.add_child(cancel_button)
	send_button.text = "Send"
	send_button.tooltip_text = "Ctrl+Enter"
	send_button.pressed.connect(submit)
	buttons.add_child(send_button)


## A checkbox for each thing that a report attaches by itself.
func _attached() -> HFlowContainer:
	var row: HFlowContainer = HFlowContainer.new()
	var label: Label = Label.new()
	label.text = "Attach:"
	row.add_child(label)
	for contributor: Contributor in _feedback.contributors:
		var choices: Dictionary[String, String] = contributor.choices()
		for key: String in choices:
			var box: CheckBox = CheckBox.new()
			box.text = choices[key]
			box.button_pressed = _feedback.settings.attaches(key)
			box.toggled.connect(_on_attached.bind(key))
			boxes[key] = box
			row.add_child(box)
	row.visible = not boxes.is_empty()
	return row


func _on_attached(on: bool, key: String) -> void:
	var error: String = _feedback.settings.attach(key, on)
	if error != "":
		say(error)


func _toolbar() -> HBoxContainer:
	var bar: HBoxContainer = HBoxContainer.new()
	var group: ButtonGroup = ButtonGroup.new()
	for tool: String in Canvas.Tool:
		var button: Button = Button.new()
		button.text = tool.capitalize()
		button.toggle_mode = true
		button.button_group = group
		button.button_pressed = Canvas.Tool[tool] == canvas.tool
		button.focus_mode = Control.FOCUS_NONE
		button.pressed.connect(func() -> void: canvas.tool = Canvas.Tool[tool])
		tools[tool] = button
		bar.add_child(button)
	var undo: Button = Button.new()
	undo.text = "Undo"
	undo.focus_mode = Control.FOCUS_NONE
	undo.pressed.connect(canvas.undo)
	bar.add_child(undo)
	return bar


func _build_settings() -> void:
	settings_box.hide()
	server_field.text = _feedback.settings.server
	server_field.placeholder_text = "https://..."
	key_file_field.text = _feedback.settings.key_file
	key_file_field.placeholder_text = "the full path of a file"
	ffmpeg_field.text = _feedback.settings.ffmpeg
	ffmpeg_field.placeholder_text = "found by itself in the usual places"
	for field: Array in [
		["The Overseer server's address", server_field], ["The file that holds your key", key_file_field],
		["The ffmpeg program, for voice messages", ffmpeg_field],
	]:
		var label: Label = Label.new()
		label.text = field[0]
		settings_box.add_child(label)
		settings_box.add_child(field[1])
	var keep: Button = Button.new()
	keep.text = "Keep these"
	keep.pressed.connect(func() -> void:
		if _keep_settings():
			say("Kept, for every project on this machine.", false))
	settings_box.add_child(keep)
