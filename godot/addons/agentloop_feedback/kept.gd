extends RefCounted
## The reports not in the tracker yet, on the disk, so that a game that stops loses none: the next to start sends them.
## Each is one file, `<game>_<id>.report`, and beside it `<id>.sent` says how far it got. Neither holds the key nor the
## server's address.
##
## Games of one project share the folder, and the engine cannot tell whether a process that it did not start still
## runs. So a game that has reports here touches `<game>.alive` every few seconds, and another takes them over, by
## renaming them to its own, only once that is old or gone.

const FOLDER: String = "user://agentloop_feedback/outbox"
const FORMAT: int = 1
## How often the game says that it runs.
const TOUCH_MSEC: int = 5000
const DIGEST: int = 32
## What is left of a report that is gone is forgotten after this many seconds.
const FORGET: float = 3600.0

## After how many seconds of silence a game counts as stopped.
var stale: float = 20.0
## How often to look again while another game's reports are here.
var look_msec: int = 10000
## Whether the last look() found reports of a game that still runs.
var others: bool = false

## This game, by its process and its start, as the system gives the number of a process again.
var _game: String = "%d-%d" % [OS.get_process_id(), int(Time.get_unix_time_from_system() * 1000.0)]
## By Time.get_ticks_msec().
var _touched: int = 0
var _looked: int = 0


## A name for a new report. In the order of their names the oldest is first.
static func new_id() -> String:
	return "%016d-%08x" % [int(Time.get_unix_time_from_system() * 1000000.0), randi()]


## Says that this game runs. To be called before it has any report here.
func touch() -> void:
	_touched = Time.get_ticks_msec()
	DirAccess.make_dir_recursive_absolute(FOLDER)
	var file: FileAccess = FileAccess.open(_alive(_game), FileAccess.WRITE)
	if file != null:
		file.store_8(1)


func touch_if_due() -> void:
	if Time.get_ticks_msec() - _touched >= TOUCH_MSEC:
		touch()


## This game has nothing here any more, or ends: what it leaves is at once the next one's.
func rest() -> void:
	_remove(_alive(_game))


func look_is_due() -> bool:
	return others and Time.get_ticks_msec() - _looked >= look_msec


## Takes over the reports of games that have stopped, and returns their ids, the oldest first.
func look() -> Array[String]:
	_looked = Time.get_ticks_msec()
	others = false
	var taken: Array[String] = []
	if not DirAccess.dir_exists_absolute(FOLDER):
		return taken
	var files: PackedStringArray = DirAccess.get_files_at(FOLDER)
	var ids: Array[String] = []
	for file: String in files:
		if file.get_extension() != "report":
			continue
		var game: String = file.get_slice("_", 0)
		var id: String = file.get_basename().get_slice("_", 1)
		ids.append(id)
		if game == _game:
			continue
		if _runs(game):
			others = true
			continue
		if taken.is_empty():
			touch()
		# Of two that try, one finds it gone.
		if DirAccess.rename_absolute(FOLDER.path_join(file), _report(id)) == OK:
			taken.append(id)
	_tidy(files, ids)
	taken.sort()
	return taken


## Whether the report is still this game's. Another takes it over if this one stood still, as in the debugger.
func has(id: String) -> bool:
	return FileAccess.file_exists(_report(id))


## For a thread, as it is megabytes. Returns whether it is kept.
func write(id: String, report: Dictionary) -> bool:
	return _store(_report(id), report)


## For a thread. Returns {} for one that cannot be read, which is then set aside.
func read(id: String) -> Dictionary:
	var report: Dictionary = _load(_report(id))
	if report.get("words") is String and report.get("title") is String and report.get("sender") is Dictionary \
			and report.get("sections") is Array and (report["sections"] as Array).all(_is_section):
		return report
	var aside: String = _report(id).get_basename() + ".damaged"
	if DirAccess.rename_absolute(_report(id), aside) == OK:
		push_warning("AgentLoop Feedback: a report that was kept could not be read, and is now %s." % aside)
	return {}


## Small, and so written each time it changes.
func write_progress(id: String, progress: Dictionary) -> void:
	_store(_progress(id), progress)


## {} if there is none.
func read_progress(id: String) -> Dictionary:
	return _load(_progress(id)) if FileAccess.file_exists(_progress(id)) else {}


## It is in the tracker, or given up.
func forget(id: String) -> void:
	if has(id):
		_remove(_report(id))
		_remove(_progress(id))


func _report(id: String) -> String:
	return "%s/%s_%s.report" % [FOLDER, _game, id]


func _progress(id: String) -> String:
	return "%s/%s.sent" % [FOLDER, id]


static func _alive(game: String) -> String:
	return "%s/%s.alive" % [FOLDER, game]


static func _is_section(section: Variant) -> bool:
	if not section is Dictionary:
		return false
	return section.has("error") or (section.get("text") is String and section.get("files") is Array)


func _runs(game: String) -> bool:
	return FileAccess.file_exists(_alive(game)) and _age(_alive(game)) <= stale


## In seconds. A clock that was set back must not keep a file young for ever.
static func _age(path: String) -> float:
	return absf(Time.get_unix_time_from_system() - FileAccess.get_modified_time(path))


## What games that were killed left, but for their reports.
func _tidy(files: PackedStringArray, ids: Array[String]) -> void:
	for file: String in files:
		var path: String = FOLDER.path_join(file)
		var game: String = file.get_basename().get_slice("_", 0)
		match file.get_extension():
			"alive", "tmp":
				if game != _game and not _runs(game):
					_remove(path)
			"sent":
				if file.get_basename() not in ids and FileAccess.file_exists(path) and _age(path) > FORGET:
					_remove(path)


static func _remove(path: String) -> void:
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(path)


## Whole or not at all: under another name first. What it holds follows its digest, as a file may be cut short by a
## crash of the system, and the engine's own reading of such a one puts errors in the log.
func _store(path: String, value: Dictionary) -> bool:
	value["format"] = FORMAT
	var bytes: PackedByteArray = var_to_bytes(value)
	var part: String = "%s/%s_%s.tmp" % [FOLDER, _game, path.get_file().replace("_", "-")]
	var file: FileAccess = FileAccess.open(part, FileAccess.WRITE)
	if file == null:
		return false
	file.store_buffer(_digest(bytes))
	file.store_buffer(bytes)
	file.flush()
	var stored: bool = file.get_error() == OK
	file.close()
	if stored and DirAccess.rename_absolute(part, path) == OK:
		return true
	_remove(part)
	return false


static func _load(path: String) -> Dictionary:
	var all: PackedByteArray = FileAccess.get_file_as_bytes(path)
	var bytes: PackedByteArray = all.slice(DIGEST)
	if bytes.is_empty() or _digest(bytes) != all.slice(0, DIGEST):
		return {}
	var value: Variant = bytes_to_var(bytes)
	return value if value is Dictionary and value.get("format") == FORMAT else {}


static func _digest(bytes: PackedByteArray) -> PackedByteArray:
	var hashing: HashingContext = HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	hashing.update(bytes)
	return hashing.finish()
