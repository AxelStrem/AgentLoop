extends RefCounted
## The game held still while one of the plugin's windows is open: paused, its mouse free, and its own dialogs ready for
## another window. release() puts it all back as it was.

var _tree: SceneTree
var _was_paused: bool
var _mouse_mode: Input.MouseMode
## The game's own dialog that had the keyboard, or null.
var _focused: Window
## Dialogs that are not exclusive for the while: see _set_exclusive_aside().
var _set_aside: Array[Window] = []


func _init(tree: SceneTree) -> void:
	_tree = tree
	_was_paused = tree.paused
	_mouse_mode = Input.mouse_mode
	tree.paused = true
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	for window: Window in windows(tree):
		if window.has_focus():
			_focused = window
	_set_exclusive_aside()


## Every window in the tree but the root, a parent before its children. Without those of the plugin that have closed
## in this frame.
static func windows(tree: SceneTree) -> Array[Window]:
	var all: Array[Window] = []
	for window: Window in tree.root.find_children("*", "Window", true, false):
		if not window.is_queued_for_deletion():
			all.append(window)
	return all


## Closes the plugin's window and gives the game back.
func release(ours: Window) -> void:
	# Before the window goes: the engine would give the focus to the root, which closes the game's popups and leaves
	# an exclusive dialog without the keyboard.
	_focus_back()
	# Hidden at once, as it holds the keyboard until it is gone.
	ours.hide()
	# Only now that there is one window less, for the reason they were set aside.
	for window: Variant in _set_aside:
		if is_instance_valid(window):
			window.exclusive = true
	_set_aside.clear()
	ours.queue_free()
	_tree.paused = _was_paused
	Input.mouse_mode = _mouse_mode


## The engine crashes when the root gets another window while an exclusive dialog is inside a window that draws its
## dialogs itself: it looks for that dialog among the root's. So such a dialog is not exclusive for the while.
func _set_exclusive_aside() -> void:
	for window: Window in windows(_tree):
		var parent: Window = window.get_parent().get_window()
		if window.visible and window.exclusive and parent != _tree.root and parent.gui_embed_subwindows:
			window.exclusive = false
			_set_aside.append(window)


## To the dialog that had it, and to the windows it is in.
func _focus_back() -> void:
	if not is_instance_valid(_focused) or not _focused.is_inside_tree():
		_focused = null
		return
	var window: Window = _focused
	while window != _tree.root:
		if window.visible:
			window.grab_focus()
		window = window.get_parent().get_window()
	_focused = null
