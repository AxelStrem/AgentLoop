extends Window
## What the plugin's windows share. They are windows and not layers of the game's own interface, because a window takes
## the keyboard for itself: typing here does not reach the game's _input().

## The engine's sizes of text times this, which makes 14 of its usual 16: that is large for windows over a game. A share
## and not a size, so that a project that scales the engine's theme still has it scaled here.
const TEXT: float = 14.0 / 16.0
## Of the text above, for what is secondary: 12 as a rule.
const SMALL: float = 12.0 / 14.0
## Around and between the parts.
const GAP: int = 10


## Before it enters the tree.
func prepare(root: Window) -> void:
	theme = _look()
	process_mode = Node.PROCESS_MODE_ALWAYS
	# Until appear(): what kind of window it is can be set only while it is hidden.
	hide()
	# A game drawn at a low resolution and scaled up has too few pixels for text.
	if root.content_scale_mode == Window.CONTENT_SCALE_MODE_VIEWPORT and "force_native" in self \
			and DisplayServer.has_feature(DisplayServer.FEATURE_SUBWINDOWS):
		set("force_native", true)


## The engine's own look, whatever theme the game sets, in smaller text. A copy, as the game draws with that one too.
static func _look() -> Theme:
	var own: Theme = ThemeDB.get_default_theme().duplicate()
	own.default_font_size = roundi(own.default_font_size * TEXT)
	# The engine sets a size for each kind of control as well, which the default does not reach.
	for type: String in own.get_font_size_type_list():
		for each: String in own.get_font_size_list(type):
			own.set_font_size(each, type, roundi(own.get_font_size(each, type) * TEXT))
	return own


func small_size() -> int:
	return roundi(theme.default_font_size * SMALL)


## Shows it over the whole game, or as a window of the system's of the size given.
func appear(native_size: Vector2i) -> void:
	show()
	if is_embedded():
		borderless = true
		_cover()
		get_tree().root.size_changed.connect(_cover)
	else:
		size = native_size
		move_to_center()
	grab_focus()


func _cover() -> void:
	position = Vector2i.ZERO
	size = Vector2i(get_tree().root.get_visible_rect().size)


## What fills it, with a margin inside.
static func panel(color: Color) -> PanelContainer:
	var made: PanelContainer = PanelContainer.new()
	var flat: StyleBoxFlat = StyleBoxFlat.new()
	flat.bg_color = color
	flat.set_content_margin_all(GAP)
	made.add_theme_stylebox_override("panel", flat)
	return made
