extends "contributor.gd"
## The game's picture as the hotkey was pressed, and the same with what was drawn on it.

const Background = preload("background.gd")
const Settings = preload("settings.gd")
const QUALITY: float = 0.9

## The clean picture, or null where the game draws none, as under --headless.
var picture: Image
## Lines drawn over it, each a PackedVector2Array in the picture's own pixels.
var lines: Array[PackedVector2Array] = []

var _settings: Settings


func capture(feedback: Node) -> void:
	_settings = feedback.get("settings")
	lines.clear()
	# Nothing is drawn yet.
	_settings.attach("drawing", false)
	picture = feedback.call("take_picture")


func choices() -> Dictionary[String, String]:
	if picture == null:
		return {}
	return {"screenshot": "Screenshot", "drawing": "Drawing"}


func choice_tooltips() -> Dictionary[String, String]:
	return {
		"screenshot": "Screenshot: the game as it was on the screen at the hotkey.",
		"drawing": "Drawing: the screenshot with what you drew on it. Ticked as you start to draw.",
	}


func has_work() -> bool:
	return not lines.is_empty()


## The width of a drawn line, in the picture's pixels.
func line_width() -> float:
	return maxf(3.0, picture.get_width() / 320.0)


func collect() -> Dictionary:
	if picture == null:
		return {"text": "", "files": []}
	var clean: bool = _settings.attaches("screenshot")
	var marked: bool = _settings.attaches("drawing") and not lines.is_empty()
	if not clean and not marked:
		return {"text": "", "files": []}
	# Encoding takes a fifth of a second. The thread has copies, as the overlay goes on drawing.
	var webp: Dictionary = await Background.run(
			encoded.bind(picture.duplicate(), lines.duplicate(), line_width(), clean, marked))
	var texts: Array[String] = []
	var files: Array = []
	if marked:
		files.append({"name": "marked.webp", "mime": "image/webp", "data": webp["marked"]})
		texts.append("![the game, with what I drew on it]({{marked.webp}})")
	if clean:
		files.append({"name": "screenshot.webp", "mime": "image/webp", "data": webp["clean"]})
		if marked:
			texts.append("Without the drawing:")
		texts.append("![the game]({{screenshot.webp}})")
	return {"text": "\n\n".join(texts), "files": files}


## The pictures that are asked for, as "clean" and "marked". It draws on the image it is given.
static func encoded(image: Image, drawn: Array[PackedVector2Array], width: float, clean: bool, marked: bool) -> Dictionary:
	var all: Dictionary = {}
	if clean:
		all["clean"] = image.save_webp_to_buffer(true, QUALITY)
	if marked:
		mark(image, drawn, width)
		all["marked"] = image.save_webp_to_buffer(true, QUALITY)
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
