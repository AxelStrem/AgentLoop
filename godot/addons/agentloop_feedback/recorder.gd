extends Node
## Records the microphone: a player of it on a muted bus, made while it is needed, with an effect that keeps what
## passes. It works while the game is paused, as its player does and the audio server never pauses.

const INPUT_SETTING: String = "audio/driver/enable_input"
const BUS: StringName = &"AgentLoopFeedbackVoice"
## Below this nobody spoke: a microphone that is muted, or that the system keeps from the game, gives plain zeros.
const SILENCE: float = 0.0005

## What is recorded. The tests put a sound of their own here.
var source: AudioStream = AudioStreamMicrophone.new()
var recording: bool = false
## The loudest sample since the last look, and since the start. 1 is as loud as it gets.
var level: float = 0.0
var loudest: float = 0.0

var _player: AudioStreamPlayer = AudioStreamPlayer.new()
var _kept: AudioEffectRecord
## Beside the first for the level alone: a muted bus reports none.
var _passing: AudioEffectCapture
var _started: int = 0


## Whether the game was started with the microphone allowed.
static func allowed() -> bool:
	return bool(ProjectSettings.get_setting_with_override(INPUT_SETTING))


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	_player.bus = BUS
	# With surround speakers there is an effect for each pair, and the one that records is the last pair's.
	_player.mix_target = AudioStreamPlayer.MIX_TARGET_SURROUND
	add_child(_player)


func _process(_delta: float) -> void:
	if recording:
		_look()


func _exit_tree() -> void:
	if recording:
		stop()


func seconds() -> float:
	return (Time.get_ticks_msec() - _started) / 1000.0 if recording else 0.0


func start() -> void:
	var bus: int = AudioServer.get_bus_index(BUS)
	if bus < 0:
		bus = AudioServer.bus_count
		AudioServer.add_bus()
		AudioServer.set_bus_name(bus, BUS)
	AudioServer.set_bus_mute(bus, true)
	_kept = AudioEffectRecord.new()
	_passing = AudioEffectCapture.new()
	_passing.buffer_length = 0.5
	AudioServer.add_bus_effect(bus, _kept)
	AudioServer.add_bus_effect(bus, _passing)
	level = 0.0
	loudest = 0.0
	_player.stream = source
	# A game in slow motion may slow all its sounds, and this must not be one of them.
	_player.pitch_scale = 1.0 / AudioServer.playback_speed_scale
	_player.play()
	_kept.set_recording_active(true)
	_started = Time.get_ticks_msec()
	recording = true


## Ends it and returns what was recorded, 16 bits and stereo, or null when there is nothing in it to hear.
func stop() -> AudioStreamWAV:
	_kept.set_recording_active(false)
	_look()
	recording = false
	_player.stop()
	var sound: AudioStreamWAV = _kept.get_recording() if loudest >= SILENCE else null
	var bus: int = AudioServer.get_bus_index(BUS)
	while bus >= 0 and AudioServer.get_bus_effect_count(bus) > 0:
		AudioServer.remove_bus_effect(bus, 0)
	_kept = null
	_passing = null
	# The player fades out for a moment more, and without its bus that would be heard on the main one.
	get_tree().create_timer(0.3, true, false, true).timeout.connect(_remove_bus)
	return sound


static func _remove_bus() -> void:
	var bus: int = AudioServer.get_bus_index(BUS)
	# With effects on it, another recording has begun.
	if bus > 0 and AudioServer.get_bus_effect_count(bus) == 0:
		AudioServer.remove_bus(bus)


func _look() -> void:
	level = 0.0
	for frame: Vector2 in _passing.get_buffer(_passing.get_frames_available()):
		level = maxf(level, maxf(absf(frame.x), absf(frame.y)))
	loudest = maxf(loudest, level)
