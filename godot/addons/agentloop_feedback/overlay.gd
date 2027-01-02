extends "plugin_window.gd"
## What the hotkey opens.

const Feedback = preload("feedback.gd")
const Settings = preload("settings.gd")
const Contributor = preload("contributor.gd")
const Canvas = preload("canvas.gd")
const SettingsFields = preload("settings_fields.gd")

## Of the side column: the plugin's own six boxes under Attach take one line in it.
const SIDE_WIDTH: int = 376
## Inside an Attach box, left and right of it and between its mark and its label: half the engine's, for the same.
const BOX_MARGIN: int = 2

var words: TextEdit = TextEdit.new()
var canvas: Canvas = Canvas.new()
var send_button: Button = Button.new()
var cancel_button: Button = Button.new()
var status: Label = Label.new()
var settings_box: SettingsFields = SettingsFields.new()
var tools: Dictionary[String, Button] = {}
## What the report attaches, by contributor.gd's keys.
var boxes: Dictionary[String, CheckBox] = {}

var _feedback: Node
## Escape was pressed once with something to lose.
var _asked: bool = false
## Something is drawn on the picture.
var _drawn: bool = false


func setup(feedback: Node) -> void:
	_feedback = feedback
	title = "Feedback"
	prepare(feedback.get_tree().root)
	_build()


func _ready() -> void:
	close_requested.connect(cancel)
	window_input.connect(_on_input)
	appear(Vector2i(DisplayServer.screen_get_usable_rect(DisplayServer.window_get_current_screen()).size * 0.8))
	if _feedback.settings.complete():
		words.grab_focus()
	else:
		settings_box.show()
		settings_box.server_field.grab_focus()
	if _feedback.outbox.failure != "":
		say_waiting()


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
	if not _asked and (words.text.strip_edges() != "" or _has_work()):
		_asked = true
		say("Press Cancel or Escape again to throw this report away.")
		return
	_feedback.close()


## Hands the report over and closes at once, unless something is missing that can be known now.
func submit() -> void:
	_asked = false
	if words.text.strip_edges() == "" and not _said():
		say("Say what it is about first.")
		words.grab_focus()
		return
	if settings_box.visible or not _feedback.settings.complete():
		settings_box.show()
		if not _keep_settings():
			return
	var error: String = _feedback.send(words.text)
	if error != "":
		say(error)
		return
	_feedback.close()


func say(message: String, wrong: bool = true) -> void:
	status.text = message
	status.modulate = Color("ffb86b") if wrong else Color.WHITE
	status.show()


## An earlier report was not sent, which is settled once this one is out of the way.
func say_waiting() -> void:
	# What it replaces may be the question whether to throw this one away.
	_asked = false
	say("An earlier report was not sent. %s It is tried again when you send this one; Cancel shows it." % _feedback.outbox.failure)


## The report is not what it was when Escape asked: it asks anew.
func changed() -> void:
	_asked = false


func _said() -> bool:
	return _feedback.contributors.any(func(each: Contributor) -> bool: return each.has_words())


func _has_work() -> bool:
	return _feedback.contributors.any(func(each: Contributor) -> bool: return each.has_work())


func _keep_settings() -> bool:
	var error: String = settings_box.keep()
	if error != "":
		say(error)
		return false
	settings_box.hide()
	return true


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
		margin.add_theme_constant_override("margin_" + side, GAP)
	back.add_child(margin)
	var row: HBoxContainer = HBoxContainer.new()
	row.add_theme_constant_override("separation", GAP)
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
	side_column.custom_minimum_size.x = SIDE_WIDTH
	side_column.add_theme_constant_override("separation", 6)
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

	# Between what the person says, above, and what goes along with it.
	side_column.add_child(HSeparator.new())
	side_column.add_child(_attached())
	# Takes no line until there is something to say.
	status.hide()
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


## A checkbox for each thing that a report attaches by itself, under a small heading.
func _attached() -> VBoxContainer:
	var group: VBoxContainer = VBoxContainer.new()
	group.add_theme_constant_override("separation", 2)
	var heading: Label = Label.new()
	heading.text = "Attach"
	heading.add_theme_font_size_override("font_size", small_size())
	heading.modulate = Color(1, 1, 1, 0.6)
	group.add_child(heading)
	# The plugin's own fit on one line. It wraps for those of a part of the game's, or where a window is narrow.
	var row: HFlowContainer = HFlowContainer.new()
	# Each box has a margin of its own inside, so this is on top of that.
	row.add_theme_constant_override("h_separation", 2)
	group.add_child(row)
	for contributor: Contributor in _feedback.contributors:
		var choices: Dictionary[String, String] = contributor.choices()
		var tooltips: Dictionary[String, String] = contributor.choice_tooltips()
		for key: String in choices:
			var box: CheckBox = CheckBox.new()
			box.text = choices[key]
			box.tooltip_text = tooltips.get(key, "")
			box.add_theme_font_size_override("font_size", small_size())
			box.button_pressed = _feedback.settings.attaches(key)
			_tighten(box)
			box.toggled.connect(_on_attached.bind(key))
			boxes[key] = box
			row.add_child(box)
	group.visible = not boxes.is_empty()
	# It sends nothing while nothing is drawn.
	if boxes.has("drawing"):
		boxes["drawing"].disabled = true
		canvas.stroked.connect(_on_stroked)
	return group


## Narrower than the engine's boxes. The styles are copies: the game draws with the engine's own.
func _tighten(box: CheckBox) -> void:
	box.add_theme_constant_override("h_separation", BOX_MARGIN)
	for state: String in theme.get_stylebox_list("CheckBox"):
		var style: StyleBox = theme.get_stylebox(state, "CheckBox").duplicate()
		style.content_margin_left = BOX_MARGIN
		style.content_margin_right = BOX_MARGIN
		box.add_theme_stylebox_override(state, style)


## The first stroke ticks Drawing and undoing the last unticks it. Between them the box is the person's.
func _on_stroked() -> void:
	var drawn: bool = not _feedback.pictures.lines.is_empty()
	if drawn != _drawn:
		_drawn = drawn
		boxes["drawing"].disabled = not drawn
		boxes["drawing"].button_pressed = drawn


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
	settings_box.setup(_feedback.settings)
	var keep: Button = Button.new()
	keep.text = "Keep these"
	keep.pressed.connect(func() -> void:
		if _keep_settings():
			say("Kept, for every project on this machine.", false))
	settings_box.add_child(keep)
