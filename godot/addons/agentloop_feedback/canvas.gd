extends Control
## The picture, to draw on and to point at things in. What is drawn is kept in the picture's own pixels, in pictures.gd's `lines`.

const Pictures = preload("pictures.gd")

enum Tool { PEN, ARROW, CIRCLE, PICK }

## A click with the PICK tool, in the picture's pixels.
signal picked(at: Vector2)
## A stroke began or one was taken back, so that whether anything is drawn may have changed.
signal stroked

var tool: Tool = Tool.PEN
## Off while a report is being sent.
## Outlines of nodes in the picture's pixels, two points a line. They are shown here alone, and not in the report's picture.
var chosen: PackedVector2Array = []:
	set(lines):
		chosen = lines
		queue_redraw()
var hovered: PackedVector2Array = []:
	set(lines):
		hovered = lines
		queue_redraw()

var _pictures: Pictures
var _texture: ImageTexture
var _from: Vector2
var _drawing: bool = false
## How many lines each stroke added, for undo: an arrow is two.
var _strokes: Array[int] = []


func setup(pictures: Pictures) -> void:
	_pictures = pictures
	if pictures.picture != null:
		_texture = ImageTexture.create_from_image(pictures.picture)
	mouse_default_cursor_shape = Control.CURSOR_CROSS
	resized.connect(queue_redraw)


func picture_size() -> Vector2:
	return _texture.get_size()


func undo() -> void:
	if not _strokes.is_empty():
		_drawing = false
		_take_back()
		queue_redraw()
		stroked.emit()


## Not for `stroked`: an arrow or a circle is taken back and drawn anew as it is dragged.
func _take_back() -> void:
	_pictures.lines.resize(_pictures.lines.size() - _strokes.pop_back())


## Where the picture is drawn: as large as fits, in the middle.
func shown() -> Rect2:
	var full: Vector2 = _texture.get_size()
	var fitted: Vector2 = full * minf(size.x / full.x, size.y / full.y)
	return Rect2((size - fitted) / 2.0, fitted)


func _on_picture(at: Vector2) -> Vector2:
	var rect: Rect2 = shown()
	return ((at - rect.position) * _texture.get_size() / rect.size).clamp(Vector2.ZERO, _texture.get_size())


func _gui_input(event: InputEvent) -> void:
	if _texture == null:
		return
	var button: InputEventMouseButton = event as InputEventMouseButton
	if button != null and button.button_index == MOUSE_BUTTON_LEFT:
		if tool == Tool.PICK:
			if button.pressed and shown().has_point(button.position):
				picked.emit(_on_picture(button.position))
		elif button.pressed and shown().has_point(button.position):
			_from = _on_picture(button.position)
			_drawing = true
			_add([PackedVector2Array([_from])])
			stroked.emit()
		elif not button.pressed:
			_drawing = false
		accept_event()
	elif event is InputEventMouseMotion and _drawing:
		var to: Vector2 = _on_picture((event as InputEventMouseMotion).position)
		if tool == Tool.PEN:
			# Taken out and put back, as a packed array in an array is a copy.
			var line: PackedVector2Array = _pictures.lines.pop_back()
			line.append(to)
			_pictures.lines.append(line)
		else:
			_take_back()
			_add(_arrow(_from, to) if tool == Tool.ARROW else _circle(_from, to))
		queue_redraw()
		accept_event()


func _add(lines: Array[PackedVector2Array]) -> void:
	_pictures.lines.append_array(lines)
	_strokes.append(lines.size())
	queue_redraw()


func _arrow(from: Vector2, to: Vector2) -> Array[PackedVector2Array]:
	var back: Vector2 = (from - to).limit_length(_pictures.line_width() * 7.0)
	return [PackedVector2Array([from, to]), PackedVector2Array([to + back.rotated(0.5), to, to + back.rotated(-0.5)])]


## An ellipse in the box from corner to corner.
func _circle(from: Vector2, to: Vector2) -> Array[PackedVector2Array]:
	var line: PackedVector2Array = []
	for i: int in 65:
		line.append((from + to) / 2.0 + Vector2.from_angle(TAU * i / 64.0) * (to - from).abs() / 2.0)
	return [line]


func _draw() -> void:
	if _texture == null:
		return
	var rect: Rect2 = shown()
	draw_texture_rect(_texture, rect, false)
	var scaled: float = rect.size.x / _texture.get_size().x
	var width: float = maxf(2.0, _pictures.line_width() * scaled)
	draw_set_transform(rect.position)
	for line: PackedVector2Array in _pictures.lines:
		var points: PackedVector2Array = Transform2D.IDENTITY.scaled(Vector2.ONE * scaled) * line
		if points.size() > 1:
			draw_polyline(points, Color.RED, width, true)
		for end: Vector2 in [points[0], points[-1]]:
			draw_circle(end, width / 2.0, Color.RED)
	_outline(chosen, Color.CYAN, scaled)
	_outline(hovered, Color.YELLOW, scaled)


## With a dark edge, to be seen over any picture.
func _outline(lines: PackedVector2Array, color: Color, scaled: float) -> void:
	if lines.is_empty():
		return
	var points: PackedVector2Array = Transform2D.IDENTITY.scaled(Vector2.ONE * scaled) * lines
	draw_multiline(points, Color(0.0, 0.0, 0.0, 0.6), 5.0)
	draw_multiline(points, color, 2.0)
