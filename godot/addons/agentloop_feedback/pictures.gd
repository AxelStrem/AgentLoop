extends "contributor.gd"
## The game's picture as the hotkey was pressed, and the same with what was drawn on it.

const Background = preload("background.gd")
const QUALITY: float = 0.9

## The clean picture, or null where the game draws none, as under --headless.
var picture: Image
## Lines drawn over it, each a PackedVector2Array in the picture's own pixels.
var lines: Array[PackedVector2Array] = []


func capture(feedback: Node) -> void:
	lines.clear()
	picture = feedback.call("take_picture")


func has_work() -> bool:
	return not lines.is_empty()


## The width of a drawn line, in the picture's pixels.
func line_width() -> float:
	return maxf(3.0, picture.get_width() / 320.0)


func collect() -> Dictionary:
	if picture == null:
		return {"text": "There is no picture: the game drew none.", "files": []}
	# Encoding takes a fifth of a second. The thread has copies, as the overlay goes on drawing.
	var webp: Array = await Background.run(encoded.bind(picture.duplicate(), lines.duplicate(), line_width()))
	var files: Array = [{"name": "screenshot.webp", "mime": "image/webp", "data": webp[0]}]
	var text: String = "![the game]({{screenshot.webp}})"
	if webp.size() > 1:
		files.push_front({"name": "marked.webp", "mime": "image/webp", "data": webp[1]})
		text = "![the game, with what I drew on it]({{marked.webp}})\n\nWithout the drawing:\n\n" + text
	return {"text": text, "files": files}


static func encoded(clean: Image, drawn: Array[PackedVector2Array], width: float) -> Array:
	var all: Array = [clean.save_webp_to_buffer(true, QUALITY)]
	if not drawn.is_empty():
		mark(clean, drawn, width)
		all.append(clean.save_webp_to_buffer(true, QUALITY))
	return all


## Draws on the image itself, a round brush put down along each line, so that it needs no renderer.
static func mark(image: Image, drawn: Array[PackedVector2Array], width: float) -> void:
	if image.get_format() != Image.FORMAT_RGBA8:
		image.convert(Image.FORMAT_RGBA8)
	var size: int = ceili(width) + 2
	var brush: Image = Image.create_empty(size, size, false, Image.FORMAT_RGBA8)
	var middle: Vector2 = Vector2(size, size) / 2.0
	for y: int in size:
		for x: int in size:
			var inside: float = width / 2.0 + 0.5 - middle.distance_to(Vector2(x + 0.5, y + 0.5))
			brush.set_pixel(x, y, Color(Color.RED, clampf(inside, 0.0, 1.0)))
	var whole: Rect2i = Rect2i(0, 0, size, size)
	for line: PackedVector2Array in drawn:
		for i: int in line.size():
			var from: Vector2 = line[maxi(i - 1, 0)]
			var steps: int = maxi(1, ceili(from.distance_to(line[i]) / maxf(1.0, width / 4.0)))
			for step: int in range(1, steps + 1):
				image.blend_rect(brush, whole, Vector2i((from.lerp(line[i], float(step) / steps) - middle).round()))
