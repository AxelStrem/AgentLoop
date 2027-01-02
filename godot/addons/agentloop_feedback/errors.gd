extends "contributor.gd"
## The errors that the engine reported before the hotkey was pressed: the last few in the text, and all that is
## remembered of them, with stack traces and what the game printed, in a file.

const ErrorLog = preload("error_log.gd")
const Settings = preload("settings.gd")
const Background = preload("background.gd")
## In the text.
const SHOWN: int = 5

## Null in an exported game.
var error_log: ErrorLog

var _taken: Dictionary = {"errors": [], "printed": []}
## Milliseconds since the game started, as the log's own times are.
var _at: int = 0
var _settings: Settings


func start() -> void:
	error_log = ErrorLog.new()
	OS.add_logger(error_log)


func finish() -> void:
	if error_log != null:
		OS.remove_logger(error_log)
		error_log = null


func capture(feedback: Node) -> void:
	_settings = feedback.get("settings")
	_at = Time.get_ticks_msec()
	if error_log != null:
		_taken = error_log.taken()


func choices() -> Dictionary[String, String]:
	return {"log": "Log"}


func choice_tooltips() -> Dictionary[String, String]:
	return {"log": "Engine log: its last errors and warnings, and what the game printed."}


func collect() -> Dictionary:
	var entries: Array = _taken["errors"]
	if not _settings.attaches("log") or (entries.is_empty() and _taken["printed"].is_empty()):
		return {"text": "", "files": []}
	var errors: Array = entries.filter(func(each: Dictionary) -> bool: return each["kind"] != "WARNING")
	errors.reverse()
	var lines: Array[String] = []
	for each: Dictionary in errors.slice(0, SHOWN):
		lines.append("- `%s`%s, %.1f s before: `%s:%d` in `%s`" % [
			brief(each["message"], 300), " %d times" % each["count"] if each["count"] > 1 else "",
			(_at - each["last"]) / 1000.0, brief(each["file"], 200), each["line"], brief(each["function"], 100)])
	var text: String = "The engine reported no errors."
	if not lines.is_empty():
		text = "The engine's last errors, the latest first:\n\n" + "\n".join(lines) + "\n"
	var more: Array[String] = []
	if errors.size() > SHOWN:
		more.append(_count(errors.size() - SHOWN, "more error"))
	if entries.size() > errors.size():
		more.append(_count(entries.size() - errors.size(), "warning"))
	text += "\nThe log%s: `tracker.py fetch {{log.txt.gz}}`" % (", with " + " and ".join(more) if not more.is_empty() else "")
	return {"text": text, "files": [{"name": "log.txt.gz", "data": await Background.run(_zipped.bind(_taken, _at))}]}


static func _count(count: int, what: String) -> String:
	return "%d %s%s" % [count, what, "" if count == 1 else "s"]


## Fit for a line of code in markdown.
static func brief(text: String, most: int) -> String:
	var line: String = " ".join(text.split("\n", false)).replace("`", "'").strip_edges()
	return line if line.length() <= most else line.left(most) + "..."


static func _zipped(taken: Dictionary, at: int) -> PackedByteArray:
	return _written(taken, at).to_utf8_buffer().compress(FileAccess.COMPRESSION_GZIP)


static func _written(taken: Dictionary, at: int) -> String:
	var parts: Array[String] = [
		"Times are seconds since the game started. The report was opened at %.3f." % (at / 1000.0),
		"", "== Errors and warnings, each distinct one once, the latest last ==", "",
	]
	for each: Dictionary in taken["errors"]:
		var when: String = "%.3f" % (each["last"] / 1000.0)
		if each["count"] > 1:
			when = "%.3f to %s, %d times" % [each["first"] / 1000.0, when, each["count"]]
		parts.append("[%s] %s: %s" % [when, each["kind"], each["message"]])
		parts.append("    at: %s (%s:%d)" % [each["function"], each["file"], each["line"]])
		if each["trace"] != "":
			parts.append(each["trace"])
	parts.append_array(["", "== Printed, the latest last ==", ""])
	for each: Dictionary in taken["printed"]:
		parts.append("[%.3f] %s%s" % [each["last"] / 1000.0, "(error output) " if each["error"] else "", each["message"]])
	return "\n".join(parts) + "\n"
