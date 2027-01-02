extends Node
## The reports on their way, sent one at a time and the oldest first while the game goes on. When one fails the queue
## stops, as those behind it must not overtake it, until try_again(), add() or throw_away(). Each is kept on the disk
## until it is in the tracker, and those that a game left there as it stopped are sent first.

signal sent
## The oldest was not sent, and `failure` says why.
signal failed

const Background = preload("background.gd")
const Contributor = preload("contributor.gd")
const Kept = preload("kept.gd")
const Sender = preload("sender.gd")
const Settings = preload("settings.gd")


class Report extends RefCounted:
	## Its name on the disk.
	var id: String
	var words: String
	## For people, to know it by.
	var title: String
	## Null for one that another run of the game left, until it is its turn and it is read.
	var sender: Sender
	## One for each contributor, and empty until that has given it.
	var sections: Array[Dictionary] = []
	## By Time.get_ticks_msec().
	var made: int = Time.get_ticks_msec()
	## All of it is there, and it was written to the disk if that could be done.
	var whole: bool = false
	var on_disk: bool = false
	## The parts that failed are to be left out.
	var left_out: bool = false
	## It is another game's now, or could not be read.
	var gone: bool = false


## How long the parts of a report may take to come in. A script error in a contributor ends its collect() without an
## answer, and would hold the queue for ever.
var patience_msec: int = 120000
## Those not in the tracker yet, the oldest first.
var reports: Array[Report] = []
## Why the queue stopped, or "".
var failure: String = ""
var kept: Kept = Kept.new()

var _settings: Settings
var _running: bool = false


func setup(settings: Settings) -> void:
	_settings = settings
	process_mode = Node.PROCESS_MODE_ALWAYS


func _ready() -> void:
	_take_over()


func _process(_delta: float) -> void:
	if not reports.is_empty():
		kept.touch_if_due()
	if kept.look_is_due():
		_take_over()


## Before the game ends, once no thread writes any more.
func finish() -> void:
	kept.rest()


## Takes a report over. What the contributors hold is theirs to forget once this returns.
func add(words: String, sender: Sender, contributors: Array[Contributor]) -> void:
	var report: Report = Report.new()
	report.id = Kept.new_id()
	report.words = words
	var line: String = " ".join(words.split("\n", false)).strip_edges()
	report.title = "a voice message" if line == "" else line if line.length() <= 60 else line.left(60) + "..."
	_give(report, sender)
	report.sections.resize(contributors.size())
	reports.append(report)
	kept.touch()
	for i: int in contributors.size():
		_gather(report, i, contributors[i])
	_complete(report)
	_run()


## From the oldest on. A part that failed is left out, and the report says so.
func try_again() -> void:
	if _running or reports.is_empty():
		return
	var report: Report = reports[0]
	if report.sections.any(func(each: Dictionary) -> bool: return each.has("error")):
		_leave_out(report)
		_note(report)
	_run()


## Gives up the report that failed, and goes on with the next.
func throw_away() -> void:
	if _running or reports.is_empty():
		return
	_let_go(reports[0])
	_run()


## How many wait behind the one that failed.
func behind() -> int:
	return maxi(reports.size() - 1, 0)


## Those of games that have stopped, each to its place by its age. The one at work or that failed stays the first.
func _take_over() -> void:
	for id: String in kept.look():
		var report: Report = Report.new()
		report.id = id
		report.on_disk = true
		var at: int = 1 if (_running or failure != "") and not reports.is_empty() else 0
		while at < reports.size() and reports[at].id < id:
			at += 1
		reports.insert(at, report)
	if reports.is_empty():
		kept.rest()
	elif failure == "":
		_run()


func _give(report: Report, sender: Sender) -> void:
	report.sender = sender
	sender.advanced.connect(_note.bind(report))
	sender.may_file = _is_ours.bind(report)
	add_child(sender)


## False once another game has taken it over, as this one stood still for long. Then that one sends it.
func _is_ours(report: Report) -> bool:
	if report.on_disk and not kept.has(report.id):
		report.gone = true
	return not report.gone


func _note(report: Report) -> void:
	if report.on_disk and _is_ours(report):
		var progress: Dictionary = report.sender.progress()
		progress["left_out"] = report.left_out
		kept.write_progress(report.id, progress)


static func _leave_out(report: Report) -> void:
	report.left_out = true
	for i: int in report.sections.size():
		if report.sections[i].has("error"):
			report.sections[i] = {"text": str(report.sections[i]["error"]), "files": []}


func _let_go(report: Report) -> void:
	reports.erase(report)
	if report.on_disk:
		kept.forget(report.id)
	if report.sender != null:
		report.sender.queue_free()
	if reports.is_empty():
		kept.rest()


## Reads one that another run of the game left.
func _read(report: Report) -> void:
	var saved: Dictionary = await Background.run(kept.read.bind(report.id))
	if saved.is_empty():
		report.gone = true
		return
	report.words = saved["words"]
	report.title = saved["title"]
	report.sections.assign(saved["sections"])
	var progress: Dictionary = kept.read_progress(report.id)
	if progress.get("left_out") == true:
		_leave_out(report)
	var sender: Sender = Sender.new()
	sender.resume(saved["sender"], progress)
	_give(report, sender)
	report.whole = true


func _gather(report: Report, i: int, contributor: Contributor) -> void:
	var section: Dictionary = await contributor.collect()
	# Otherwise it was given up as too late.
	if report.sections[i].is_empty():
		report.sections[i] = section


## Waits until all parts are in, and keeps the report. For each at once, though others are before it: the game may stop
## any time.
func _complete(report: Report) -> void:
	while report.sections.any(func(each: Dictionary) -> bool: return each.is_empty()):
		if Time.get_ticks_msec() - report.made > patience_msec:
			for i: int in report.sections.size():
				if report.sections[i].is_empty():
					report.sections[i] = {"error": "A part of the report was not ready in time."}
			break
		await get_tree().process_frame
	# The thread has a list of its own, as try_again() changes this one.
	report.on_disk = await Background.run(kept.write.bind(report.id, {
		"words": report.words, "title": report.title, "sender": report.sender.identity(),
		"sections": report.sections.duplicate(),
	}))
	if not report.on_disk:
		push_warning("AgentLoop Feedback: a report could not be kept on the disk, and is lost if the game stops before it is sent.")
	report.whole = true


func _run() -> void:
	if _running:
		return
	_running = true
	failure = ""
	while not reports.is_empty() and failure == "":
		var report: Report = reports[0]
		failure = await _send(report)
		if failure == "":
			_let_go(report)
			if not report.gone:
				sent.emit()
	_running = false
	if failure != "":
		failed.emit()


func _send(report: Report) -> String:
	if report.sender == null:
		# Not in the frame in which the game starts, when nobody could be told of a failure yet.
		await get_tree().process_frame
		await _read(report)
	while not report.whole and not report.gone:
		await get_tree().process_frame
	if not _is_ours(report):
		return ""
	var errors: Array[String] = []
	for section: Dictionary in report.sections:
		if section.has("error") and section["error"] not in errors:
			errors.append(section["error"])
	if not errors.is_empty():
		return " ".join(errors) + " Try again to send the report without it."
	var sections: Array[Dictionary] = [{"text": report.words, "files": []}]
	sections.append_array(report.sections)
	var wrong: String = await report.sender.send(_settings, sections)
	# What became of one that another game has is for that one to say.
	return wrong if _is_ours(report) else ""
