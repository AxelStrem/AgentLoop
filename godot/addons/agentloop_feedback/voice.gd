extends "contributor.gd"
## A voice message. The mark `transcribe` asks a loop to write it down before it files the report.

const Encoder = preload("encoder.gd")
const VoicePanel = preload("voice_panel.gd")
const Settings = preload("settings.gd")

## Said once while the game runs.
static var _advised: bool = false

## One recording, which is the contributor's until its report is sent, and that report's from then on.
class Recording extends RefCounted:
	var sound: AudioStreamWAV
	## About it, for the person.
	var note: String = "Making it smaller..."
	## At work on `sound`, or null.
	var encoder: Encoder = Encoder.new()
	## `sound` as it is sent.
	var file: Dictionary = {}

	func stop() -> void:
		if encoder != null:
			encoder.stop()
			encoder = null


## Null if there is none.
var recording: Recording
## What was recorded, to listen to, or null.
var sound: AudioStreamWAV:
	get: return recording.sound if recording != null else null
var note: String:
	get: return recording.note if recording != null else ""
## Null while the overlay is closed.
var panel: VoicePanel

var _settings: Settings
## Those of reports on their way that are still being made smaller.
var _handed_over: Array[Recording] = []


func capture(feedback: Node) -> void:
	_settings = feedback.get("settings")
	discard()


func controls(overlay: Window) -> Control:
	panel = VoicePanel.new()
	panel.setup(self, overlay)
	return panel


func has_words() -> bool:
	return sound != null or (panel != null and panel.recorder.recording)


func discard() -> void:
	if recording != null:
		recording.stop()
		recording = null


## Before the game ends: no thread, process or file may stay behind.
func finish() -> void:
	discard()
	for each: Recording in _handed_over:
		each.stop()
	_handed_over.clear()


## A new recording, in place of any other. It is made small at once, so that sending need not wait for it.
func take(recorded: AudioStreamWAV) -> void:
	discard()
	var made: Recording = Recording.new()
	made.sound = recorded
	recording = made
	var program: String = Encoder.find(_settings.ffmpeg)
	var file: Dictionary = await made.encoder.encode(recorded, program)
	if made.encoder == null:
		return
	made.encoder = null
	made.file = file
	if file.is_empty():
		made.note = "It could not be made into a file. Record it again."
		return
	made.note = "%s, %s" % [str(file["name"]).get_extension().to_upper(), String.humanize_size((file["data"] as PackedByteArray).size())]
	if file["mime"] == "audio/wav":
		if program != "":
			made.note += ". ffmpeg could not compress it."
		elif not _advised:
			_advised = true
			made.note += ". With ffmpeg installed, recordings are about eight times smaller."


## Ends a recording that still runs.
func problem() -> String:
	if panel != null and panel.recorder.recording and not panel.stop():
		return panel.message.text
	if recording != null and recording.encoder == null and recording.file.is_empty():
		return "The recording could not be made into a file: discard it, or record it again."
	return ""


func collect() -> Dictionary:
	var mine: Recording = recording
	if mine == null:
		return {"text": "", "files": []}
	recording = null
	_handed_over.append(mine)
	while mine.encoder != null:
		await (Engine.get_main_loop() as SceneTree).process_frame
	_handed_over.erase(mine)
	if mine.file.is_empty():
		return {"error": "The voice message could not be made into a file."}
	return {"text": "![transcribe]({{%s}})" % mine.file["name"], "files": [mine.file]}
