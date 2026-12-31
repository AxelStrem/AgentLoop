extends RefCounted
## Finds the nodes at a point of the picture. It works on the paused game, with the cameras as they were in the picture.
## What is drawn in a way it cannot follow back, as a viewport's texture on a mesh, is left out.

const MOST: int = 40
## The most instances of MultiMeshes looked at one by one for a click, which takes some microseconds each.
const MOST_INSTANCES: int = 60000

## A node at the point. `lines` is its outline in the picture's pixels, two points a line.
class Found extends RefCounted:
	var node: Node
	## The node's, which outlives it.
	var id: int
	var lines: PackedVector2Array = []
	## Which instance of a MultiMesh, or -1.
	var instance: int = -1
	## Where that is in the world.
	var instance_at: Vector3

	func _init(of_node: Node) -> void:
		node = of_node
		id = of_node.get_instance_id()

## Of each viewport, by its id: its camera, and where that was.
var _cameras: Dictionary[int, Array] = {}
var _root: Window
## The plugin's own node, whose parts are never found.
var _own: Node


func capture(own: Node) -> void:
	_own = own
	_root = own.get_tree().root
	_cameras.clear()
	var viewports: Array[Node] = _root.find_children("*", "Viewport", true, false)
	viewports.append(_root)
	for viewport: Viewport in viewports:
		var camera: Camera3D = viewport.get_camera_3d()
		if camera != null:
			_cameras[viewport.get_instance_id()] = [camera, camera.get_camera_transform()]


## The nodes at `at`, a point in the picture's pixels: what is in front first, and last what draws nothing itself.
func find(at: Vector2, picture_size: Vector2) -> Array[Found]:
	var seen: Array[Found] = []
	var unseen: Array[Found] = []
	_in_viewport(_root, Transform2D.IDENTITY.scaled(picture_size), at, seen, unseen)
	seen.append_array(unseen)
	return seen.slice(0, MOST)


## `frame` takes the unit square to where the viewport is in the picture.
func _in_viewport(viewport: Viewport, frame: Transform2D, at: Vector2, seen: Array[Found], unseen: Array[Found]) -> void:
	var visible: Vector2 = viewport.get_visible_rect().size
	if visible.x <= 0.0 or visible.y <= 0.0 or is_zero_approx(frame.determinant()) \
			or not Rect2(Vector2.ZERO, Vector2.ONE).has_point(frame.affine_inverse() * at):
		return
	var to_picture: Transform2D = frame * Transform2D.IDENTITY.scaled(Vector2.ONE / visible) * viewport.global_canvas_transform
	if is_zero_approx(to_picture.determinant()):
		return
	var items: Array[Dictionary] = []
	var windows: Array[Window] = []
	for child: Node in viewport.get_children(true):
		_walk(child, {"layer": 0, "z": 0, "alpha": 1.0, "clipped": false}, to_picture, at, items, windows)
	# The game's own dialogs are drawn over all the rest of the viewport they are in.
	windows.reverse()
	for window: Window in windows:
		if viewport.gui_embed_subwindows and window.visible:
			_in_viewport(window, to_picture * Transform2D(0.0, Vector2(window.size), 0.0, Vector2(window.position)),
					at, seen, unseen)
	items.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["order"] > b["order"])
	for item: Dictionary in items:
		var node: CanvasItem = item["node"]
		if node is SubViewportContainer:
			for child: Node in node.get_children():
				if child is SubViewport:
					var size: Vector2 = node.size if node.stretch else Vector2(child.size)
					_in_viewport(child, to_picture * node.get_global_transform_with_canvas() * Transform2D.IDENTITY.scaled(size),
							at, seen, unseen)
		var found: Found = Found.new(node)
		var corners: PackedVector2Array = item["corners"]
		for i: int in 4:
			found.lines.append_array([corners[i], corners[(i + 1) % 4]])
		(seen if _draws(node) else unseen).append(found)
	_in_space(viewport, to_picture, at, seen)


## Gathers the items at the point, and the windows, down to other viewports. `above` is what a node has of its parents.
func _walk(node: Node, above: Dictionary, to_picture: Transform2D, at: Vector2, items: Array[Dictionary],
		windows: Array[Window]) -> void:
	if node == _own:
		return
	if node is Viewport:
		if node is Window:
			windows.append(node)
		return
	var here: Dictionary = {"layer": above["layer"], "z": 0, "alpha": 1.0, "clipped": false}
	var item: CanvasItem = node as CanvasItem
	if node is CanvasLayer:
		here["layer"] = node.layer
	elif item != null:
		here["z"] = item.z_index + (above["z"] if item.z_as_relative else 0)
		here["alpha"] = item.modulate.a * above["alpha"]
		here["clipped"] = above["clipped"]
		var place: Transform2D = to_picture * item.get_global_transform_with_canvas()
		if item.is_visible_in_tree() and not is_zero_approx(place.determinant()):
			var local: Vector2 = place.affine_inverse() * at
			var box: Rect2 = _box(item, local)
			var inside: bool = box.has_area() and box.has_point(local)
			if inside and not here["clipped"] and here["alpha"] * item.self_modulate.a > 0.01:
				var corners: PackedVector2Array = [
					box.position, Vector2(box.end.x, box.position.y), box.end, Vector2(box.position.x, box.end.y)]
				items.append({"node": item, "corners": place * corners, "order": [here["layer"], here["z"], items.size()]})
			if item is Control and item.clip_contents and not inside:
				here["clipped"] = true
	for child: Node in node.get_children(true):
		_walk(child, here, to_picture, at, items, windows)


## The item's rectangle in its own coordinates, or an empty one where it has none or is not at the point.
static func _box(item: CanvasItem, at: Vector2) -> Rect2:
	if item is Control:
		return Rect2(Vector2.ZERO, item.size)
	if item is Sprite2D:
		return item.get_rect() if item.texture != null else Rect2()
	if item is AnimatedSprite2D:
		var frames: SpriteFrames = item.sprite_frames
		if frames == null or not frames.has_animation(item.animation) or item.frame >= frames.get_frame_count(item.animation):
			return Rect2()
		var texture: Texture2D = frames.get_frame_texture(item.animation, item.frame)
		if texture == null:
			return Rect2()
		return Rect2(item.offset - (texture.get_size() / 2.0 if item.centered else Vector2.ZERO), texture.get_size())
	if item is MeshInstance2D:
		if item.mesh == null:
			return Rect2()
		var solid: AABB = item.mesh.get_aabb()
		return Rect2(solid.position.x, solid.position.y, solid.size.x, solid.size.y)
	if item is Polygon2D:
		if not Geometry2D.is_point_in_polygon(at - item.offset, item.polygon):
			return Rect2()
		var around: Rect2 = Rect2(at, Vector2.ZERO)
		for point: Vector2 in item.polygon:
			around = around.expand(point + item.offset)
		return around
	if item is TileMapLayer:
		if item.tile_set == null:
			return Rect2()
		var cell: Vector2i = item.local_to_map(at)
		var size: Vector2 = item.tile_set.tile_size
		return Rect2(item.map_to_local(cell) - size / 2.0, size) if item.get_cell_source_id(cell) != -1 else Rect2()
	return Rect2()


## Whether there is something of its own to see. Controls that only arrange others often cover the whole screen.
static func _draws(item: CanvasItem) -> bool:
	if item is not Control or item.has_method("_draw"):
		return true
	if item is Container:
		return item is PanelContainer or item is TabContainer or item is SubViewportContainer
	if item is ColorRect:
		return item.color.a > 0.01 or item.material != null
	return item.get_class() != "Control"


func _in_space(viewport: Viewport, to_picture: Transform2D, at: Vector2, seen: Array[Found]) -> void:
	var kept: Array = _cameras.get(viewport.get_instance_id(), [])
	if kept.is_empty() or not is_instance_valid(kept[0]) or viewport.disable_3d:
		return
	var camera: Camera3D = kept[0]
	if not camera.is_inside_tree() or camera.get_viewport() != viewport:
		return
	# From where the camera is now to where it was: something may move it though the game is paused.
	var back: Transform3D = kept[1] * camera.get_camera_transform().affine_inverse()
	var point: Vector2 = to_picture.affine_inverse() * at
	var from: Vector3 = back * camera.project_ray_origin(point)
	var along: Vector3 = back.basis * camera.project_ray_normal(point)
	var hits: Array[Dictionary] = []
	var known: Dictionary[int, bool] = {}
	var instances_left: Array[int] = [MOST_INSTANCES]
	# It finds what is drawn, whether or not it has a collision shape, by the box around each.
	for id: int in RenderingServer.instances_cull_ray(from, from + along * camera.far, camera.get_world_3d().scenario):
		var node: Node3D = instance_from_id(id) as Node3D
		if known.has(id) or node == null or not _is_seen(node, camera):
			continue
		known[id] = true
		var hit: Dictionary = _hit(node, from, along, instances_left)
		if hit.is_empty():
			continue
		hit["node"] = node
		hits.append(hit)
	hits.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["order"] < b["order"])
	for hit: Dictionary in hits:
		var found: Found = Found.new(hit["node"])
		if hit.has("instance"):
			found.instance = hit["instance"]
			found.instance_at = hit["place"].origin
		found.lines = _edges(camera, back, to_picture, hit["place"], hit["box"])
		seen.append(found)


func _is_seen(node: Node3D, camera: Camera3D) -> bool:
	if not node.is_visible_in_tree() or _own.is_ancestor_of(node):
		return false
	if node is VisualInstance3D:
		# Lights, probes and the like have a box too.
		return (node is GeometryInstance3D or node is Decal) and node.layers & camera.cull_mask != 0 \
				and not (node is GeometryInstance3D and node.cast_shadow == GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY)
	return true


## {"order", "place", "box"}, and "instance" of a MultiMesh: boxes that the ray enters first come first, then those it misses, as the node's own box
## can be smaller than the one the engine culls by, and last those that hold the camera. Empty for a MultiMesh of which
## no instance is on the ray.
static func _hit(node: Node3D, from: Vector3, along: Vector3, instances_left: Array[int]) -> Dictionary:
	var boxes: Array[Array] = []
	if node is MultiMeshInstance3D:
		var many: MultiMesh = node.multimesh
		var numbers: PackedFloat32Array = _instances(many, instances_left)
		if not numbers.is_empty():
			return nearest_instance(numbers, many.instance_count, _shown(many), many.mesh.get_aabb(), node.global_transform, from, along)
	if node is VisualInstance3D:
		boxes.append([node.global_transform, node.get_aabb()])
	elif node is GridMap:
		var meshes: Array = node.get_meshes()
		for i: int in range(0, meshes.size(), 2):
			boxes.append([node.global_transform * (meshes[i] as Transform3D), (meshes[i + 1] as Mesh).get_aabb()])
	var best: Dictionary = {"order": [3, 0.0, 0.0], "place": node.global_transform, "box": AABB()}
	for each: Array in boxes:
		var place: Transform3D = each[0]
		var box: AABB = each[1]
		var middle: float = maxf(0.0, (place * box.get_center() - from).dot(along))
		var entry: float = _entry(place, box, from, along)
		# The box of a mesh on a skeleton is that of its rest pose.
		var posed: bool = node is MeshInstance3D and node.skin != null
		var order: Array = [0, entry, (place * box).get_volume()]
		if entry == INF:
			order = [0 if posed else 1, middle, order[2]]
		elif entry <= 0.0:
			order = [2, middle, order[2]]
		if order < best["order"]:
			best = {"order": order, "place": place, "box": box}
	return best


static func _shown(many: MultiMesh) -> int:
	return many.instance_count if many.visible_instance_count < 0 else many.visible_instance_count


## The numbers of all its instances, or none where they cannot be read, as under --headless, or are too many.
static func _instances(many: MultiMesh, instances_left: Array[int]) -> PackedFloat32Array:
	if many == null or many.mesh == null or many.transform_format != MultiMesh.TRANSFORM_3D or _shown(many) > instances_left[0]:
		return PackedFloat32Array()
	instances_left[0] -= _shown(many)
	# All at once, as asking for one keeps a copy of them all in memory from then on.
	var numbers: PackedFloat32Array = many.buffer
	var stride: int = 12 + (4 if many.use_colors else 0) + (4 if many.use_custom_data else 0)
	return numbers if numbers.size() == stride * many.instance_count else PackedFloat32Array()


## The nearest of the first `shown` instances on the ray, as _hit() gives it, or {}. The box around them all may be as
## large as the scene. `numbers` is a MultiMesh's buffer, `box` its mesh's and `at` where its node is.
static func nearest_instance(numbers: PackedFloat32Array, count: int, shown: int, box: AABB, at: Transform3D,
		from: Vector3, along: Vector3) -> Dictionary:
	if is_zero_approx(at.basis.determinant()):
		return {}
	@warning_ignore("integer_division")
	var stride: int = numbers.size() / count
	var middle: Vector3 = box.get_center()
	var radius: float = box.size.length() / 2.0
	var to_local: Transform3D = at.affine_inverse()
	var start: Vector3 = to_local * from
	var step: Vector3 = (to_local.basis * along).normalized()
	var best: Dictionary = {}
	for i: int in shown:
		var o: int = i * stride
		var x: Vector3 = Vector3(numbers[o], numbers[o + 1], numbers[o + 2])
		var y: Vector3 = Vector3(numbers[o + 4], numbers[o + 5], numbers[o + 6])
		var z: Vector3 = Vector3(numbers[o + 8], numbers[o + 9], numbers[o + 10])
		var origin: Vector3 = Vector3(numbers[o + 3], numbers[o + 7], numbers[o + 11])
		# Most are far off the ray, which a ball around each tells at once.
		var away: Vector3 = Vector3(x.dot(middle), y.dot(middle), z.dot(middle)) + origin - start
		var reach: float = radius * radius * (x.length_squared() + y.length_squared() + z.length_squared())
		if away.cross(step).length_squared() > reach:
			continue
		var place: Transform3D = at * Transform3D(Basis(x, y, z).transposed(), origin)
		var entry: float = _entry(place, box, from, along)
		if entry == INF:
			continue
		var order: Array = [0 if entry > 0.0 else 2, entry, (place * box).get_volume()]
		if best.is_empty() or order < best["order"]:
			best = {"order": order, "place": place, "box": box, "instance": i}
	return best


## How far along the ray it enters the box: 0 from within, INF if it misses.
static func _entry(place: Transform3D, box: AABB, from: Vector3, along: Vector3) -> float:
	if is_zero_approx(place.basis.determinant()):
		return INF
	var to_local: Transform3D = place.affine_inverse()
	var start: Vector3 = to_local * from
	var step: Vector3 = to_local.basis * along
	var enters: float = 0.0
	var leaves: float = INF
	for axis: int in 3:
		if is_zero_approx(step[axis]):
			if start[axis] < box.position[axis] or start[axis] > box.end[axis]:
				return INF
			continue
		var one: float = (box.position[axis] - start[axis]) / step[axis]
		var other: float = (box.end[axis] - start[axis]) / step[axis]
		enters = maxf(enters, minf(one, other))
		leaves = minf(leaves, maxf(one, other))
	return enters if enters <= leaves else INF


## The box's twelve edges in the picture, each cut where it goes behind the camera.
static func _edges(camera: Camera3D, back: Transform3D, to_picture: Transform2D, place: Transform3D, box: AABB) -> PackedVector2Array:
	var lines: PackedVector2Array = []
	var now: Transform3D = back.affine_inverse() * place
	var from_camera: Transform3D = camera.get_camera_transform()
	var to_camera: Transform3D = from_camera.affine_inverse() * now
	var front: float = -camera.near * 1.01
	for corner: int in 8:
		for bit: int in [1, 2, 4]:
			if corner & bit:
				continue
			var a: Vector3 = to_camera * box.get_endpoint(corner)
			var b: Vector3 = to_camera * box.get_endpoint(corner | bit)
			if a.z > front and b.z > front:
				continue
			if a.z > front:
				a = a.lerp(b, (front - a.z) / (b.z - a.z))
			elif b.z > front:
				b = b.lerp(a, (front - b.z) / (a.z - b.z))
			lines.append(to_picture * camera.unproject_position(from_camera * a))
			lines.append(to_picture * camera.unproject_position(from_camera * b))
	return lines
