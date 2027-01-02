extends RefCounted
## Where reports go. The project says which tracker and which hotkey, and how to take and open the game's own state,
## for everyone who works on it. The server's address, the path of the key file and that of ffmpeg are each
## developer's own, in a file outside the project. The key itself is read when a report is sent, and never stored,
## printed or shown.

const TRACKER: String = "agentloop_feedback/tracker"
const HOTKEY: String = "agentloop_feedback/hotkey"
## A static function that gives the game's own state, and the command that opens such a state. See docs/godot.md.
const STATE: String = "agentloop_feedback/state_function"
const RESTORE: String = "agentloop_feedback/restore_command"
## F8 stops the game in the editor, and F12 breaks into a debugger on Windows.
const DEFAULTS: Dictionary = {TRACKER: "", HOTKEY: "F9", STATE: "", RESTORE: ""}
## Boxes that hold for the report in the overlay alone, and are never in the file: pictures.gd ticks the drawing's.
const OF_ONE_REPORT: Array[String] = ["drawing"]
## The file's section for the boxes. An earlier version kept them under "attach", where an absent one counted as ticked:
## what is there says nothing now, and is not read.
const TICKED: String = "ticked"
const HINTS: Dictionary = {
	TRACKER: "alice/projects/game.os", HOTKEY: "F9, or Ctrl+Shift+B", STATE: "res://report.gd:state_of",
	RESTORE: "tools/replay.sh <state>",
}

var server: String = ""
var key_file: String = ""
## Where ffmpeg is, or "" to look for it.
var ffmpeg: String = ""
## What a report attaches, by contributor.gd's keys, as the person last ticked it. What is not here is not attached.
var attached: Dictionary[String, bool] = {}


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
		ffmpeg = str(file.get_value("voice", "ffmpeg", ""))
		if file.has_section(TICKED):
			for key: String in file.get_section_keys(TICKED):
				if key not in OF_ONE_REPORT:
					attached[key] = bool(file.get_value(TICKED, key))


## Keeps them for every project on this machine. Returns what is wrong with them, or "" once they are kept.
func keep(new_server: String, new_key_file: String, new_ffmpeg: String = ffmpeg) -> String:
	new_server = new_server.strip_edges().rstrip("/")
	new_key_file = new_key_file.strip_edges()
	new_ffmpeg = new_ffmpeg.strip_edges()
	if not (new_server.begins_with("https://") or new_server.begins_with("http://")):
		return "The server's address begins with https:// or http://."
	# Somebody will paste the key itself here, and it must not end up in the settings.
	if not new_key_file.is_absolute_path() or not FileAccess.file_exists(new_key_file):
		return "Give the full path of a file that holds the key, not the key itself."
	if new_ffmpeg != "" and not (new_ffmpeg.is_absolute_path() and FileAccess.file_exists(new_ffmpeg)):
		return "Give the full path of the ffmpeg program, or leave it empty."
	var file: ConfigFile = ConfigFile.new()
	file.load(path())
	file.set_value("server", "url", new_server)
	file.set_value("server", "key_file", new_key_file)
	file.set_value("voice", "ffmpeg", new_ffmpeg)
	DirAccess.make_dir_recursive_absolute(path().get_base_dir())
	if file.save(path()) != OK:
		return "The settings could not be saved."
	server = new_server
	key_file = new_key_file
	ffmpeg = new_ffmpeg
	return ""


func attaches(key: String) -> bool:
	return attached.get(key, false)


## Kept at once, so that it holds for the next report even if this one is cancelled, but for those of one report.
## Returns what went wrong, or "".
func attach(key: String, on: bool) -> String:
	attached[key] = on
	if key in OF_ONE_REPORT:
		return ""
	var file: ConfigFile = ConfigFile.new()
	file.load(path())
	file.set_value(TICKED, key, on)
	DirAccess.make_dir_recursive_absolute(path().get_base_dir())
	return "" if file.save(path()) == OK else "This choice could not be saved, and holds until the game ends."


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
