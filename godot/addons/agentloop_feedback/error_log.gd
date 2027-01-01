extends Logger
## Remembers the engine's recent errors and warnings, and what the game printed. The engine calls it from any thread,
## also in the middle of an error, so it holds a mutex, does little, and never prints or fails itself.

## Of each kind, as many as are kept.
const MOST: int = 200
const LONGEST: int = 2000
const KINDS: Dictionary = {
	ERROR_TYPE_ERROR: "ERROR", ERROR_TYPE_WARNING: "WARNING", ERROR_TYPE_SCRIPT: "SCRIPT ERROR", ERROR_TYPE_SHADER: "SHADER ERROR",
}

var _mutex: Mutex = Mutex.new()
## Each distinct error once, by its kind, place and message, the last seen last. An error of every frame would
## otherwise push out all others within seconds.
var _errors: Dictionary[String, Dictionary] = {}
var _printed: Array[Dictionary] = []
## How many errors there were at all. Each entry has the number of its last one.
var _count: int = 0


func _log_error(function: String, file: String, line: int, code: String, rationale: String, _editor_notify: bool,
		error_type: int, script_backtraces: Array[ScriptBacktrace]) -> void:
	var now: int = Time.get_ticks_msec()
	var message: String = (rationale if rationale != "" else code).left(LONGEST)
	# An error of the engine's own code, as push_error() is, is placed at the script's line that led to it.
	if error_type != ERROR_TYPE_SCRIPT:
		for trace: ScriptBacktrace in script_backtraces:
			if trace.get_frame_count() > 0:
				function = trace.get_frame_function(0)
				file = trace.get_frame_file(0)
				line = trace.get_frame_line(0)
				break
	var key: String = "%d %s:%d %s" % [error_type, file, line, message]
	_mutex.lock()
	var entry: Dictionary = _errors.get(key, {})
	if entry.is_empty():
		var traces: Array[String] = []
		for trace: ScriptBacktrace in script_backtraces:
			if trace.get_frame_count() > 0:
				traces.append(trace.format(4))
		entry = {
			"kind": KINDS.get(error_type, "ERROR"), "message": message, "function": function, "file": file, "line": line,
			"trace": "\n".join(traces), "count": 0, "first": now,
		}
	entry["count"] += 1
	entry["last"] = now
	_count += 1
	entry["number"] = _count
	# Put in again at the end, as a dictionary keeps the order of insertion.
	_errors.erase(key)
	_errors[key] = entry
	if _errors.size() > MOST:
		for oldest: String in _errors:
			_errors.erase(oldest)
			break
	_mutex.unlock()


func _log_message(message: String, error: bool) -> void:
	var entry: Dictionary = {"message": message.left(LONGEST).strip_edges(false), "error": error, "last": Time.get_ticks_msec()}
	_mutex.lock()
	_printed.append(entry)
	if _printed.size() > MOST:
		_printed.pop_front()
	_mutex.unlock()


## Copies, the last seen last: {"errors": [...], "printed": [...]}.
func taken() -> Dictionary:
	_mutex.lock()
	var copy: Dictionary = {"errors": _errors.values().duplicate(true), "printed": _printed.duplicate(true)}
	_mutex.unlock()
	return copy
