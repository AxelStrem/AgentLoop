extends "contributor.gd"
## A voice message. The mark `transcribe` asks a loop to write it down before it files the report.

const Encoder = preload("encoder.gd")
const VoicePanel = preload("voice_panel.gd")
const Settings = preload("settings.gd")

## Said once while the game runs.
static var _advised: bool = false

## What was recorded, to listen to, or null.
var sound: AudioStreamWAV
## About the recording, for the person.
var note: String = ""
## Null while the overlay is closed.
var panel: VoicePanel

var _settings: Settings
## At work on `sound`, or null.
var _encoder: Encoder
## `sound` as it is sent.
var _file: Dictionary = {}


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
	if _encoder != null:
		_encoder.stop()
		_encoder = null
	sound = null
	note = ""
	_file = {}


## A new recording, in place of any other. It is made small at once, so that sending need not wait for it.
func take(recorded: AudioStreamWAV) -> void:
	discard()
	sound = recorded
	note = "Making it smaller..."
	var encoder: Encoder = Encoder.new()
	_encoder = encoder
	var program: String = Encoder.find(_settings.ffmpeg)
	var file: Dictionary = await encoder.encode(recorded, program)
	if _encoder != encoder:
		return
	_encoder = null
	_file = file
	if file.is_empty():
		note = "It could not be made into a file. Record it again."
		return
	note = "%s, %s" % [str(file["name"]).get_extension().to_upper(), String.humanize_size((file["data"] as PackedByteArray).size())]
	if file["mime"] == "audio/wav":
		if program != "":
			note += ". ffmpeg could not compress it."
		elif not _advised:
			_advised = true
			note += ". With ffmpeg installed, recordings are about eight times smaller."


func collect() -> Dictionary:
	if panel != null and panel.recorder.recording and not panel.stop():
		return {"error": panel.message.text}
	while _encoder != null:
		await (Engine.get_main_loop() as SceneTree).process_frame
	if sound == null:
		return {"text": "", "files": []}
	if _file.is_empty():
		return {"error": "The recording could not be made into a file: discard it, or record it again."}
	return {"text": "![transcribe]({{%s}})" % _file["name"], "files": [_file]}
