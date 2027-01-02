extends Node
## The reports on their way, sent one at a time and the oldest first while the game goes on. When one fails the queue
## stops, as those behind it must not overtake it, until try_again(), add() or throw_away().

signal sent
## The oldest was not sent, and `failure` says why.
signal failed

const Contributor = preload("contributor.gd")
const Sender = preload("sender.gd")
const Settings = preload("settings.gd")


class Report extends RefCounted:
	var words: String
	## For people, to know it by.
	var title: String
	var sender: Sender
	## One for each contributor, and empty until that has given it.
	var sections: Array[Dictionary] = []
	## By Time.get_ticks_msec().
	var made: int = Time.get_ticks_msec()


## How long the parts of a report may take to come in. A script error in a contributor ends its collect() without an
## answer, and would hold the queue for ever.
var patience_msec: int = 120000
## Those not in the tracker yet, the oldest first.
var reports: Array[Report] = []
## Why the queue stopped, or "".
var failure: String = ""

var _settings: Settings
var _running: bool = false


func setup(settings: Settings) -> void:
	_settings = settings
	process_mode = Node.PROCESS_MODE_ALWAYS


## Takes a report over. What the contributors hold is theirs to forget once this returns.
func add(words: String, sender: Sender, contributors: Array[Contributor]) -> void:
	var report: Report = Report.new()
	report.words = words
	var line: String = " ".join(words.split("\n", false)).strip_edges()
	report.title = "a voice message" if line == "" else line if line.length() <= 60 else line.left(60) + "..."
	report.sender = sender
	add_child(sender)
	report.sections.resize(contributors.size())
	reports.append(report)
	for i: int in contributors.size():
		_gather(report, i, contributors[i])
	_run()


## From the oldest on. A part that failed is left out, and the report says so.
func try_again() -> void:
	if _running or reports.is_empty():
		return
	var sections: Array[Dictionary] = reports[0].sections
	for i: int in sections.size():
		if sections[i].has("error"):
			sections[i] = {"text": sections[i]["error"], "files": []}
	_run()


## Gives up the report that failed, and goes on with the next.
func throw_away() -> void:
	if _running or reports.is_empty():
		return
	(reports.pop_front() as Report).sender.queue_free()
	_run()


## How many wait behind the one that failed.
func behind() -> int:
	return maxi(reports.size() - 1, 0)


func _gather(report: Report, i: int, contributor: Contributor) -> void:
	var section: Dictionary = await contributor.collect()
	# Otherwise it was given up as too late.
	if report.sections[i].is_empty():
		report.sections[i] = section


func _run() -> void:
	if _running:
		return
	_running = true
	failure = ""
	while not reports.is_empty() and failure == "":
		var report: Report = reports[0]
		failure = await _send(report)
		if failure == "":
			reports.pop_front()
			report.sender.queue_free()
			sent.emit()
	_running = false
	if failure != "":
		failed.emit()


func _send(report: Report) -> String:
	while report.sections.any(func(each: Dictionary) -> bool: return each.is_empty()):
		if Time.get_ticks_msec() - report.made > patience_msec:
			for i: int in report.sections.size():
				if report.sections[i].is_empty():
					report.sections[i] = {"error": "A part of the report was not ready in time."}
			break
		await get_tree().process_frame
	var errors: Array[String] = []
	for section: Dictionary in report.sections:
		if section.has("error") and section["error"] not in errors:
			errors.append(section["error"])
	if not errors.is_empty():
		return " ".join(errors) + " Try again to send the report without it."
	var sections: Array[Dictionary] = [{"text": report.words, "files": []}]
	sections.append_array(report.sections)
	return await report.sender.send(_settings, sections)
