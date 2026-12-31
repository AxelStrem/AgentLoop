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
const Facts = preload("facts.gd")
const Overlay = preload("overlay.gd")
const Sender = preload("sender.gd")

var settings: Settings = Settings.new()
var voice: Voice = Voice.new()
var pictures: Pictures = Pictures.new()
var picks: Picks = Picks.new()
var errors: Errors = Errors.new()
## Null while it is closed.
var overlay: Overlay
## The sections of a report after the typed words, in this order.
var contributors: Array[Contributor] = []

var _facts: Facts
var _sender: Sender
var _hotkey: Key = KEY_NONE
var _was_paused: bool = false
var _mouse_mode: Input.MouseMode = Input.MOUSE_MODE_VISIBLE


func _init() -> void:
	# As early as can be, so that what goes wrong while the first scene loads is known too.
	if OS.has_feature("editor"):
		errors.start()


func _ready() -> void:
	# True for whatever the editor's program runs, and false in an exported game.
	if not OS.has_feature("editor"):
		set_process_input(false)
		queue_free()
		return
	process_mode = Node.PROCESS_MODE_ALWAYS
	settings.read()
	_facts = Facts.new()
	contributors = [voice, pictures, picks, errors, _facts]
	_hotkey = OS.find_keycode_from_string(Settings.of_project(Settings.HOTKEY))
	if _hotkey == KEY_NONE:
		push_warning("AgentLoop Feedback: %s names no key, so nothing opens it." % Settings.HOTKEY)


func _exit_tree() -> void:
	errors.finish()
	if _facts != null:
		_facts.finish()


## Another part of every report, put before the block of facts, which ends it.
func add_contributor(contributor: Contributor) -> void:
	contributors.insert(contributors.find(_facts), contributor)


func _input(event: InputEvent) -> void:
	var key: InputEventKey = event as InputEventKey
	if key != null and key.pressed and not key.echo and _hotkey != KEY_NONE and overlay == null \
			and key.get_keycode_with_modifiers() == _hotkey:
		get_viewport().set_input_as_handled()
		open()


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
	overlay = Overlay.new()
	overlay.setup(self)
	add_child(overlay)
	opened.emit()


func close() -> void:
	if overlay == null:
		return
	# Hidden at once, as it holds the keyboard until it is gone.
	overlay.hide()
	overlay.queue_free()
	overlay = null
	_sender.queue_free()
	_sender = null
	get_tree().paused = _was_paused
	Input.mouse_mode = _mouse_mode
	closed.emit()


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
