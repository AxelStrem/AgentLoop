extends Node
## The autoload. The hotkey takes the game's picture, pauses the game and opens the overlay; closing it puts the
## game back as it was, and what was sent goes on its way behind the game. It does nothing in an exported game.

signal opened
signal closed
## A report has arrived in the tracker.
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
const Outbox = preload("outbox.gd")
const FailedPanel = preload("failed_panel.gd")
const Hold = preload("hold.gd")
const Background = preload("background.gd")

var settings: Settings = Settings.new()
var voice: Voice = Voice.new()
var pictures: Pictures = Pictures.new()
var picks: Picks = Picks.new()
var errors: Errors = Errors.new()
var snapshot: Snapshot = Snapshot.new(errors)
## Null while it is closed.
var overlay: Overlay
## Null unless a report has failed and waits for a decision.
var failed_panel: FailedPanel
var outbox: Outbox
## The sections of a report after the typed words, in this order.
var contributors: Array[Contributor] = []

var _facts: Facts
## Of the report in the overlay.
var _sender: Sender
var _hotkey: Key = KEY_NONE
## While one of the two windows is open.
var _hold: Hold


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
	outbox = Outbox.new()
	outbox.setup(settings)
	outbox.sent.connect(sent.emit)
	outbox.failed.connect(_on_failed)
	add_child(outbox)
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
	for window: Node in Hold.windows(get_tree()):
		_listen(window)
	get_tree().node_added.connect(_listen)


func _exit_tree() -> void:
	voice.finish()
	Background.finish()
	# After the threads, which may just have written a report.
	if outbox != null:
		outbox.finish()
	errors.finish()
	if _sender != null:
		_sender.free()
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
	if key != null and key.pressed and not key.echo and overlay == null and failed_panel == null \
			and key.get_keycode_with_modifiers() == _hotkey:
		# The key goes no further, or it would be typed into the overlay. set_input_as_handled() does not hold it
		# here, as the window forgets that when it passes the key on.
		if not window.is_input_disabled():
			window.set_disable_input(true)
			window.set_disable_input.call_deferred(false)
		open()


func open() -> void:
	if overlay != null or failed_panel != null:
		return
	for contributor: Contributor in contributors:
		contributor.capture(self)
	# From now on, as it knows the report by its moment.
	_sender = Sender.new()
	_hold = Hold.new(get_tree())
	overlay = Overlay.new()
	overlay.setup(self)
	add_child(overlay)
	opened.emit()


func close() -> void:
	if overlay == null:
		return
	_hold.release(overlay)
	_hold = null
	overlay = null
	if _sender != null:
		_sender.free()
		_sender = null
	closed.emit()
	# It waited, not to come up over the typing.
	if outbox.failure != "":
		_show_failed()


## Hands the open report over, to be sent while the game goes on. Returns what keeps it from that, or "": then the
## overlay is to be closed.
func send(words: String) -> String:
	var wrong: String = Sender.problem(settings)
	for contributor: Contributor in contributors:
		if wrong == "":
			wrong = contributor.problem()
	if wrong != "":
		return wrong
	var sender: Sender = _sender
	_sender = null
	outbox.add(words, sender, contributors)
	return ""


func close_failed() -> void:
	if failed_panel == null:
		return
	_hold.release(failed_panel)
	_hold = null
	failed_panel = null


func _on_failed() -> void:
	if overlay != null:
		overlay.say_waiting()
	else:
		_show_failed()


func _show_failed() -> void:
	_hold = Hold.new(get_tree())
	failed_panel = FailedPanel.new()
	failed_panel.setup(self, outbox, settings)
	add_child(failed_panel)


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
