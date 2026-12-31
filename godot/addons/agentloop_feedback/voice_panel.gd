extends VBoxContainer
## The voice message's part of the overlay: record, see the level and the time, listen, discard, record again.

const Recorder = preload("recorder.gd")
## The server takes files of 16 MB, and as WAV this is 15.
const MOST_SECONDS: float = 480.0
## How long nothing may come from the microphone before it is said.
const SILENT_SECONDS: float = 2.0
const NO_SOUND: String = "No sound comes from the microphone. Is one connected and not muted, and may this program use it?"

var recorder: Recorder = Recorder.new()
var record_button: Button = Button.new()
var listen_button: Button = Button.new()
var discard_button: Button = Button.new()
var time: Label = Label.new()
var meter: ProgressBar = ProgressBar.new()
var message: Label = Label.new()

## voice.gd, which holds the recording, and cannot be named here as it names this.
var _voice: RefCounted
var _overlay: Window
var _player: AudioStreamPlayer = AudioStreamPlayer.new()
## What went wrong, until the next recording.
var _wrong: String = ""


func setup(voice: RefCounted, overlay: Window) -> void:
	_voice = voice
	_overlay = overlay
	var row: HBoxContainer = HBoxContainer.new()
	add_child(row)
	for button: Button in [record_button, listen_button, discard_button]:
		row.add_child(button)
	discard_button.text = "Discard"
	time.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	time.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	row.add_child(time)
	meter.max_value = 1.0
	meter.step = 0.0
	meter.show_percentage = false
	meter.custom_minimum_size.y = 8
	add_child(meter)
	message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(message)
	add_child(recorder)
	add_child(_player)
	record_button.pressed.connect(_on_record)
	listen_button.pressed.connect(_on_listen)
	discard_button.pressed.connect(_on_discard)
	if not Recorder.allowed():
		_wrong = "Voice messages are off in this project. In the editor, use Project > Tools > AgentLoop Feedback: Turn On Voice Messages, and start the game again."
	_show()


func _process(delta: float) -> void:
	if recorder.recording:
		var loud: float = clampf(remap(linear_to_db(maxf(recorder.level, 0.0001)), -60.0, 0.0, 0.0, 1.0), 0.0, 1.0)
		meter.value = maxf(loud, meter.value - delta * 1.5)
		if recorder.seconds() >= MOST_SECONDS:
			if stop():
				_wrong = "It stopped at %d minutes, the most one can be." % roundi(MOST_SECONDS / 60.0)
	_show()


## Closed or sent: nothing of the recording stays.
func _exit_tree() -> void:
	# The overlay may have been opened again before this one was freed.
	if _voice.panel == self:
		_voice.panel = null
		_voice.discard()


## Ends the recording and hands it over. False if there was nothing to hear in it, which `message` then says.
func stop() -> bool:
	var sound: AudioStreamWAV = recorder.stop()
	if sound == null:
		_wrong = NO_SOUND
	else:
		_voice.take(sound)
	_show()
	return sound != null


func _on_record() -> void:
	if recorder.recording:
		stop()
		return
	_player.stop()
	_voice.discard()
	_overlay.changed()
	_wrong = ""
	meter.value = 0.0
	recorder.start()
	_show()


func _on_listen() -> void:
	if _player.playing:
		_player.stop()
		return
	_player.stream = _voice.sound
	_player.pitch_scale = 1.0 / AudioServer.playback_speed_scale
	_player.play()


func _on_discard() -> void:
	_player.stop()
	_wrong = ""
	_voice.discard()


func _show() -> void:
	var recorded: bool = _voice.sound != null
	var busy: bool = _overlay.is_sending()
	record_button.text = "Stop" if recorder.recording else "Record again" if recorded else "Record voice"
	record_button.disabled = busy or not Recorder.allowed()
	listen_button.text = "Stop listening" if _player.playing else "Listen"
	listen_button.visible = recorded
	discard_button.visible = recorded
	discard_button.disabled = busy
	meter.visible = recorder.recording
	time.visible = recorder.recording or recorded
	var seconds: int = int(recorder.seconds() if recorder.recording else _voice.sound.get_length() if recorded else 0.0)
	@warning_ignore("integer_division")
	time.text = "%d:%02d" % [seconds / 60, seconds % 60]
	var silent: bool = recorder.recording and recorder.seconds() > SILENT_SECONDS and recorder.loudest < Recorder.SILENCE
	message.text = NO_SOUND if silent else " ".join([_wrong, _voice.note]).strip_edges()
	message.visible = message.text != ""
