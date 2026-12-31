extends RefCounted
## Where reports go. The project says which tracker and which hotkey, for everyone who works on it. The server's
## address and the path of the key file are each developer's own, in a file outside the project. The key itself is
## read when a report is sent, and never stored, printed or shown.

const TRACKER: String = "agentloop_feedback/tracker"
const HOTKEY: String = "agentloop_feedback/hotkey"
## F8 stops the game in the editor, and F12 breaks into a debugger on Windows.
const DEFAULTS: Dictionary = {TRACKER: "", HOTKEY: "F9"}
const HINTS: Dictionary = {TRACKER: "alice/projects/game.os", HOTKEY: "F9, or Ctrl+Shift+B"}

var server: String = ""
var key_file: String = ""


## In the editor: shows the project's settings, with their defaults.
static func declare() -> void:
	for setting: String in DEFAULTS:
		if not ProjectSettings.has_setting(setting):
			ProjectSettings.set_setting(setting, DEFAULTS[setting])
		ProjectSettings.set_initial_value(setting, DEFAULTS[setting])
		ProjectSettings.set_as_basic(setting, true)
		ProjectSettings.add_property_info({
			"name": setting, "type": TYPE_STRING, "hint": PROPERTY_HINT_PLACEHOLDER_TEXT, "hint_string": HINTS[setting],
		})


static func of_project(setting: String) -> String:
	return str(ProjectSettings.get_setting(setting, DEFAULTS[setting])).strip_edges()


static func path() -> String:
	return OS.get_config_dir().path_join("agentloop-feedback/settings.cfg")


func read() -> void:
	var file: ConfigFile = ConfigFile.new()
	if file.load(path()) == OK:
		server = str(file.get_value("server", "url", ""))
		key_file = str(file.get_value("server", "key_file", ""))


## Keeps both for every project on this machine. Returns what is wrong with them, or "" once they are kept.
func keep(new_server: String, new_key_file: String) -> String:
	new_server = new_server.strip_edges().rstrip("/")
	new_key_file = new_key_file.strip_edges()
	if not (new_server.begins_with("https://") or new_server.begins_with("http://")):
		return "The server's address begins with https:// or http://."
	# Somebody will paste the key itself here, and it must not end up in the settings.
	if not new_key_file.is_absolute_path() or not FileAccess.file_exists(new_key_file):
		return "Give the full path of a file that holds the key, not the key itself."
	var file: ConfigFile = ConfigFile.new()
	file.load(path())
	file.set_value("server", "url", new_server)
	file.set_value("server", "key_file", new_key_file)
	DirAccess.make_dir_recursive_absolute(path().get_base_dir())
	if file.save(path()) != OK:
		return "The settings could not be saved."
	server = new_server
	key_file = new_key_file
	return ""


func complete() -> bool:
	return server != "" and key_file != ""


## The key, or "" if the file has none.
func key() -> String:
	var text: String = FileAccess.get_file_as_string(key_file).strip_edges() if FileAccess.file_exists(key_file) else ""
	# It becomes a line of the request: anything but one plain word is not a key.
	for i: int in text.length():
		if text.unicode_at(i) <= 32 or text.unicode_at(i) > 126:
			return ""
	return text
