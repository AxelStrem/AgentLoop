extends Node
## The autoload. The hotkey takes the game's picture, pauses the game and opens the overlay; closing it puts the
## game back as it was. It does nothing in an exported game.

signal opened
signal closed
signal sent

const Settings = preload("settings.gd")
const Contributor = preload("contributor.gd")
const Voice = preload("voice.gd")
const Pictures = preload("pictures.gd")
const Picks = preload("picks.gd")
const Errors = preload("errors.gd")
const Snapshot = preload("snapshot.gd")
const Facts = preload("facts.gd")
const Overlay = preload("overlay.gd")
const Sender = preload("sender.gd")

var settings: Settings = Settings.new()
var voice: Voice = Voice.new()
var pictures: Pictures = Pictures.new()
var picks: Picks = Picks.new()
var errors: Errors = Errors.new()
var snapshot: Snapshot = Snapshot.new(errors)
## Null while it is closed.
var overlay: Overlay
## The sections of a report after the typed words, in this order.
var contributors: Array[Contributor] = []

var _facts: Facts
var _sender: Sender
var _hotkey: Key = KEY_NONE
var _was_paused: bool = false
var _mouse_mode: Input.MouseMode = Input.MOUSE_MODE_VISIBLE
## The game's own dialog that had the keyboard when the overlay opened, or null.
var _focused: Window
## Dialogs that are not exclusive while the overlay is open: see _set_exclusive_aside().
var _set_aside: Array[Window] = []


func _init() -> void:
	# As early as can be, so that what goes wrong while the first scene loads is known too.
	if OS.has_feature("editor"):
		errors.start()


func _ready() -> void:
	# True for whatever the editor's program runs, and false in an exported game.
	if not OS.has_feature("editor"):
		queue_free()
		return
	process_mode = Node.PROCESS_MODE_ALWAYS
	settings.read()
	_facts = Facts.new()
	# The snapshot runs code of the game's, whose errors are not those of the moment: so the errors are taken before.
	contributors = [voice, pictures, picks, errors, snapshot, _facts]
	_hotkey = OS.find_keycode_from_string(Settings.of_project(Settings.HOTKEY))
	if _hotkey == KEY_NONE:
		push_warning("AgentLoop Feedback: %s names no key, so nothing opens it." % Settings.HOTKEY)
		return
	# The root hears of every key before a dialog drawn inside it does. A dialog that is a window of the system's gets
	# its keys by itself. _input() would hear of neither while a dialog has the focus.
	_listen(get_tree().root)
	for window: Node in _windows():
		_listen(window)
	get_tree().node_added.connect(_listen)


func _exit_tree() -> void:
	errors.finish()
	if _facts != null:
		_facts.finish()


## Another part of every report, put before the block of facts, which ends it.
func add_contributor(contributor: Contributor) -> void:
	contributors.insert(contributors.find(_facts), contributor)


func _listen(node: Node) -> void:
	var window: Window = node as Window
	if window != null and not window.window_input.is_connected(_on_window_input):
		window.window_input.connect(_on_window_input.bind(window))


func _on_window_input(event: InputEvent, window: Window) -> void:
	var key: InputEventKey = event as InputEventKey
	if key != null and key.pressed and not key.echo and overlay == null and key.get_keycode_with_modifiers() == _hotkey:
		# The key goes no further, or it would be typed into the overlay. set_input_as_handled() does not hold it
		# here, as the window forgets that when it passes the key on.
		if not window.is_input_disabled():
			window.set_disable_input(true)
			window.set_disable_input.call_deferred(false)
		open()


## Every window in the tree but the root, a parent before its children.
func _windows() -> Array[Node]:
	return get_tree().root.find_children("*", "Window", true, false)


func open() -> void:
	if overlay != null:
		return
	for contributor: Contributor in contributors:
		contributor.capture(self)
	_sender = Sender.new()
	add_child(_sender)
	_was_paused = get_tree().paused
	_mouse_mode = Input.mouse_mode
	get_tree().paused = true
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	_focused = null
	for window: Window in _windows():
		if window.has_focus():
			_focused = window
	_set_exclusive_aside()
	overlay = Overlay.new()
	overlay.setup(self)
	add_child(overlay)
	opened.emit()


func close() -> void:
	if overlay == null:
		return
	# Before the overlay goes: the engine would give the focus to the root, which closes the game's popups and leaves
	# an exclusive dialog without the keyboard.
	_focus_back()
	# Hidden at once, as it holds the keyboard until it is gone.
	overlay.hide()
	# Only now that there is one window less, for the reason they were set aside.
	for window: Variant in _set_aside:
		if is_instance_valid(window):
			window.exclusive = true
	_set_aside.clear()
	overlay.queue_free()
	overlay = null
	_sender.queue_free()
	_sender = null
	get_tree().paused = _was_paused
	Input.mouse_mode = _mouse_mode
	closed.emit()


## The engine crashes when the root gets another window while an exclusive dialog is inside a window that draws its
## dialogs itself: it looks for that dialog among the root's. So such a dialog is not exclusive for the while.
func _set_exclusive_aside() -> void:
	for window: Window in _windows():
		var parent: Window = window.get_parent().get_window()
		if window.visible and window.exclusive and parent != get_tree().root and parent.gui_embed_subwindows:
			window.exclusive = false
			_set_aside.append(window)


## To the dialog that had it, and to the windows it is in.
func _focus_back() -> void:
	if not is_instance_valid(_focused) or not _focused.is_inside_tree():
		_focused = null
		return
	var window: Window = _focused
	while window != get_tree().root:
		if window.visible:
			window.grab_focus()
		window = window.get_parent().get_window()
	_focused = null


## Sends the open report. Returns what went wrong, or "": the overlay stays open either way.
func send(words: String) -> String:
	var sections: Array[Dictionary] = [{"text": words, "files": []}]
	for contributor: Contributor in contributors:
		var section: Dictionary = await contributor.collect()
		if section.has("error"):
			return section["error"]
		sections.append(section)
	var error: String = await _sender.send(settings, sections)
	if error == "":
		sent.emit()
	return error


## The last frame drawn, as it is on the screen, or null where nothing is drawn.
func take_picture() -> Image:
	if DisplayServer.get_name() == "headless":
		return null
	var root: Window = get_tree().root
	var image: Image = root.get_texture().get_image()
	if image == null or image.is_empty():
		return null
	image.convert(Image.FORMAT_RGBA8)
	# With HDR 2D the viewport holds linear light.
	if root.use_hdr_2d:
		image.linear_to_srgb()
	return image
