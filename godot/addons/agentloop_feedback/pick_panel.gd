extends VBoxContainer
## The part of the overlay that lists the nodes where the person clicked with the Pick tool, to choose from. The mouse
## over one outlines it in the picture.

const Finder = preload("finder.gd")
const Canvas = preload("canvas.gd")
const TALLEST: float = 230.0

var hint: Label = Label.new()
## A CheckBox for each node.
var list: VBoxContainer = VBoxContainer.new()

## picks.gd, which cannot be named here as it names this.
var _picks: RefCounted
var _overlay: Window
var _canvas: Canvas
var _scroll: ScrollContainer = ScrollContainer.new()


func setup(picks: RefCounted, overlay: Window) -> void:
	_picks = picks
	_overlay = overlay
	_canvas = overlay.canvas
	_canvas.picked.connect(_on_picked)
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(hint)
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(_scroll)
	list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.minimum_size_changed.connect(_fit)
	_scroll.add_child(list)
	_scroll.hide()
	hint.hide()


func _process(_delta: float) -> void:
	for box: CheckBox in list.get_children():
		box.disabled = _overlay.is_sending()
	# With no node listed yet, it says what the tool is for once it is taken up.
	if list.get_child_count() == 0 and hint.text == "":
		hint.text = "Click on something in the picture, to say which node you mean."
	hint.visible = _canvas.tool == Canvas.Tool.PICK or list.get_child_count() > 0


func _exit_tree() -> void:
	# The overlay may have been opened again before this one was freed.
	if _picks.panel == self:
		_picks.panel = null


func _on_picked(at: Vector2) -> void:
	var found: Array[Finder.Found] = _picks.finder.find(at, _canvas.picture_size())
	hint.text = "Here, the nearest first. Tick what you mean:" if not found.is_empty() else "No node was found there."
	# What was chosen elsewhere stays in sight, to be taken back.
	var listed: Array = found.map(func(each: Finder.Found) -> int: return each.id)
	for id: int in _picks.chosen:
		if id not in listed:
			found.append(_picks.chosen[id]["found"])
	for box: Node in list.get_children():
		list.remove_child(box)
		box.queue_free()
	_canvas.hovered = PackedVector2Array()
	for each: Finder.Found in found:
		if is_instance_valid(each.node):
			list.add_child(_row(each))
	_scroll.visible = list.get_child_count() > 0
	_scroll.scroll_vertical = 0


func _row(found: Finder.Found) -> CheckBox:
	var box: CheckBox = CheckBox.new()
	box.text = "%s  (%s)" % [_name_of(found.node), found.node.get_class()]
	box.tooltip_text = str(found.node.get_path())
	box.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	box.clip_text = true
	box.button_pressed = _picks.chosen.has(found.id)
	box.toggled.connect(_on_toggled.bind(found))
	box.mouse_entered.connect(func() -> void: _canvas.hovered = found.lines)
	box.mouse_exited.connect(func() -> void: _canvas.hovered = PackedVector2Array())
	return box


## A node that a script made without a name is told by the nearest parent that has one.
static func _name_of(node: Node) -> String:
	var named: Node = node
	while str(named.name).begins_with("@") and named.get_parent() != null:
		named = named.get_parent()
	return str(node.name) if named == node else "%s/..." % named.name


func _on_toggled(on: bool, found: Finder.Found) -> void:
	_picks.choose(found, on)
	_overlay.changed()
	var lines: PackedVector2Array = []
	for each: Dictionary in _picks.chosen.values():
		lines.append_array((each["found"] as Finder.Found).lines)
	_canvas.chosen = lines


func _fit() -> void:
	_scroll.custom_minimum_size.y = minf(TALLEST, list.get_combined_minimum_size().y)
