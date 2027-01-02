extends "plugin_window.gd"
## Comes up when a report could not be sent, and asks what to do with it. Nothing here has the keyboard at first, as the
## player was pressing the game's keys a moment ago.

const Outbox = preload("outbox.gd")
const Settings = preload("settings.gd")
const SettingsFields = preload("settings_fields.gd")

var heading: Label = Label.new()
var reason: Label = Label.new()
var words: TextEdit = TextEdit.new()
var fields: SettingsFields = SettingsFields.new()
var again_button: Button = Button.new()
var later_button: Button = Button.new()
var throw_button: Button = Button.new()

var _feedback: Node
var _outbox: Outbox
## Throw away was pressed once.
var _asked: bool = false


func setup(feedback: Node, outbox: Outbox, settings: Settings) -> void:
	_feedback = feedback
	_outbox = outbox
	title = "Feedback"
	prepare(feedback.get_tree().root)
	transparent_bg = true
	_build(settings)


func _ready() -> void:
	close_requested.connect(later)
	window_input.connect(_on_input)
	appear(Vector2i(600, 520))


func _on_input(event: InputEvent) -> void:
	var key: InputEventKey = event as InputEventKey
	if key != null and key.pressed and not key.echo and key.keycode == KEY_ESCAPE:
		set_input_as_handled()
		later()


func later() -> void:
	_feedback.close_failed()


func try_again() -> void:
	if fields.changed():
		var error: String = fields.keep()
		if error != "":
			reason.text = error
			return
	_feedback.close_failed()
	_outbox.try_again()


func throw_away() -> void:
	if not _asked:
		_asked = true
		throw_button.text = "Throw away for good?"
		return
	_feedback.close_failed()
	_outbox.throw_away()


func _build(settings: Settings) -> void:
	var back: ColorRect = ColorRect.new()
	back.color = Color(0, 0, 0, 0.5)
	back.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(back)
	var middle: CenterContainer = CenterContainer.new()
	middle.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(middle)
	var box: PanelContainer = panel(Color("343a46"))
	middle.add_child(box)
	var column: VBoxContainer = VBoxContainer.new()
	column.custom_minimum_size.x = 520
	column.add_theme_constant_override("separation", 8)
	box.add_child(column)

	var report: Outbox.Report = _outbox.reports[0]
	heading.text = "This report was not sent: %s" % report.title
	heading.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(heading)
	reason.text = _outbox.failure
	reason.modulate = Color("ffb86b")
	reason.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(reason)
	var behind: int = _outbox.behind()
	if behind > 0:
		var waiting: Label = Label.new()
		waiting.text = "%d more wait%s behind it." % [behind, "s" if behind == 1 else ""]
		column.add_child(waiting)
	words.text = report.words
	words.editable = false
	# To be read and copied, and not as faint as what is switched off.
	words.add_theme_color_override("font_readonly_color", Color(1, 1, 1, 0.85))
	words.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	words.custom_minimum_size.y = 90
	words.visible = report.words.strip_edges() != ""
	column.add_child(words)
	fields.setup(settings)
	column.add_child(fields)

	var buttons: HBoxContainer = HBoxContainer.new()
	column.add_child(buttons)
	throw_button.text = "Throw away"
	throw_button.pressed.connect(throw_away)
	buttons.add_child(throw_button)
	buttons.add_spacer(false)
	later_button.text = "Later"
	later_button.tooltip_text = "It is tried again with the next report you send, or when the game starts again. Escape does the same."
	later_button.pressed.connect(later)
	buttons.add_child(later_button)
	again_button.text = "Try again"
	again_button.pressed.connect(try_again)
	buttons.add_child(again_button)
