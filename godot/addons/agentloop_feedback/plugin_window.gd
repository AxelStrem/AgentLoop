extends Window
## What the plugin's windows share. They are windows and not layers of the game's own interface, because a window takes
## the keyboard for itself: typing here does not reach the game's _input().


## Before it enters the tree.
func prepare(root: Window) -> void:
	# The engine's own look, whatever theme the game sets.
	theme = ThemeDB.get_default_theme()
	process_mode = Node.PROCESS_MODE_ALWAYS
	# Until appear(): what kind of window it is can be set only while it is hidden.
	hide()
	# A game drawn at a low resolution and scaled up has too few pixels for text.
	if root.content_scale_mode == Window.CONTENT_SCALE_MODE_VIEWPORT and "force_native" in self \
			and DisplayServer.has_feature(DisplayServer.FEATURE_SUBWINDOWS):
		set("force_native", true)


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
	flat.set_content_margin_all(12)
	made.add_theme_stylebox_override("panel", flat)
	return made
